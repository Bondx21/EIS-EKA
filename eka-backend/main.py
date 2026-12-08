"""EKA API: durable source storage, scoped hybrid retrieval, evidence-first answers."""
import os
import re
import json
import hashlib
import hmac
import io
import threading
import time
from httpx import TransportError
from collections import OrderedDict, deque
from pathlib import Path
from typing import Optional

import numpy as np
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, UploadFile, File, Form, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from starlette.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ConfigDict, model_validator
from pypdf import PdfReader
from google import genai
from google.genai import types
from admin_security import AdminAuth, ReaderAuth, SourceBodyGuard, AdminNoStore
from knowledge_store import KnowledgeStore, SourceRecord, DuplicateSourceError, IndexConfigurationError
from retrieval import normalise, split_passages, hybrid_rank, lexical_rank, source_questions, question_context
from answering import (AnswerIntegrityError, answer_prompt, answer_schema, excerpt_topic,
                       related_source_excerpts, source_excerpt_answer, validate_answer)
from departments import DEPARTMENTS, normalize_department, normalize_departments, accessible_source
from generation import DEFAULT_MODEL, ProviderNotConfigured, generate_structured, diagnostic, provider_reason
from conversation import conversation_turn, plan_conversation
from chat_generation import bounded_client
from kaizen import run_kaizen, DEFAULT_MODEL as DEFAULT_KAIZEN_MODEL

load_dotenv()
ROOT = Path(__file__).resolve().parent
DOCS_DIR = Path(os.getenv("EIS_DOCS_DIR", str(ROOT)))
TEXT_DIR = DOCS_DIR / "eka_text_sources"
INDEX_DIR = Path(os.getenv("EIS_INDEX_DIR", str(ROOT / "data")))
DATABASE_PATH = Path(os.getenv("EIS_DATABASE_PATH", str(INDEX_DIR / "eka.sqlite3")))
INDEX_LOCK = threading.RLock()
UPLOAD_LOCK = threading.Lock()
PASSAGE_LOCK = threading.RLock()
BACKGROUND_INDEX = threading.Lock()
KAIZEN_CONCURRENCY = threading.BoundedSemaphore(2)
KAIZEN_RATE_LOCK = threading.RLock()
KAIZEN_GLOBAL_ATTEMPTS = deque()
KAIZEN_PRINCIPAL_ATTEMPTS = OrderedDict()
MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 300
MAX_PDF_TEXT = 250_000
MAX_TEXT_LENGTH = 200_000
MAX_SOURCE_CHUNKS = 500
EMBEDDING_MODEL = os.getenv("EIS_EMBEDDING_MODEL", "gemini-embedding-001")
EMBEDDING_DIM = int(os.getenv("EIS_EMBEDDING_DIM", "768"))
GENERATION_MODEL = os.getenv("GEMINI_GENERATION_MODEL", DEFAULT_MODEL)
KAIZEN_MODEL = os.getenv('GEMINI_KAIZEN_MODEL', DEFAULT_KAIZEN_MODEL).strip() or DEFAULT_KAIZEN_MODEL
KAIZEN_RESEARCH_PROVIDER = os.getenv('EKA_KAIZEN_RESEARCH_PROVIDER', 'wikimedia').strip().lower()
MIN_SCORE = float(os.getenv("EIS_MIN_RELEVANCE", "0.45"))
TOP_K = int(os.getenv("EIS_TOP_K", "5"))
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=GEMINI_API_KEY, http_options=types.HttpOptions(timeout=95000, retry_options=types.HttpRetryOptions(attempts=1))) if GEMINI_API_KEY else None
store = KnowledgeStore(DATABASE_PATH)
chunks, vectors = [], None
index_error = False
INDEX_RETRY_SECONDS = 60
index_retry_at = 0.0
index_failure_code = None
plain_cache_key, plain_cache_chunks = None, []

app = FastAPI(title="EKA — Enterprise Knowledge Assistant", version="4.0.0")
admin_auth = AdminAuth()
reader_auth = ReaderAuth()
app.add_middleware(SourceBodyGuard, auth=admin_auth)
app.add_middleware(AdminNoStore)
origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if x.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False,
                   allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["*"])

class HistoryQuestion(BaseModel):
    model_config = ConfigDict(extra='forbid')
    question: str = Field(min_length=1, max_length=2000)

class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    top_k: Optional[int] = Field(default=None, ge=1, le=10)
    department: Optional[str] = Field(default=None, max_length=80)
    company: Optional[str] = Field(default=None, max_length=200)
    history: list[HistoryQuestion] = Field(default_factory=list, max_length=6)

    @model_validator(mode='after')
    def bounded_history(self):
        if not self.question.strip() or any(not item.question.strip() for item in self.history):
            raise ValueError('Enter a message containing text.')
        if sum(len(item.question) for item in self.history) > 6000:
            raise ValueError('Prior questions must total at most 6000 characters.')
        return self

class KaizenRequest(ChatRequest):
    company: str = Field(min_length=1, max_length=200)

class Source(BaseModel):
    document: str
    page: int
    section: str
    version: str
    relevance: Optional[float]
    excerpt: str
    title: Optional[str] = None
    company: Optional[str] = None
    source_url: Optional[str] = None
    published_at: Optional[str] = None
    corpus_type: Optional[str] = None
    department_ids: list[str] = Field(default_factory=list)
    visibility: str = 'public'

class ChatResponse(BaseModel):
    answer: str
    grounded: bool
    refusal_reason: Optional[str] = None
    sources: list[Source]
    suggested_questions: list[str] = []
    scope: Optional[str] = None
    department_scope: Optional[str] = None
    service_error: Optional[str] = None
    model_used: Optional[str] = None
    validation_error: Optional[str] = None
    retrieval_mode: Optional[str] = None
    answer_method: Optional[str] = None
    recovery_reason: Optional[str] = None
    query_understanding: Optional[str] = None
    context_complete: Optional[bool] = None

class AdminLogin(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)

class TextSource(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    text: str = Field(min_length=20, max_length=MAX_TEXT_LENGTH)
    company: Optional[str] = Field(default=None, max_length=200)
    department_ids: list[str] = Field(default_factory=lambda: ['general'], min_length=1, max_length=len(DEPARTMENTS))
    visibility: str = 'private'

class SourceMetadata(BaseModel):
    model_config = ConfigDict(extra='forbid')
    document: str = Field(min_length=1, max_length=255)
    title: Optional[str] = Field(default=None, min_length=3, max_length=120)
    company: Optional[str] = Field(default=None, max_length=200)
    department_ids: Optional[list[str]] = Field(default=None, min_length=1, max_length=len(DEPARTMENTS))
    visibility: Optional[str] = None

def require_client():
    if client is None:
        raise ProviderNotConfigured("GEMINI_API_KEY is not configured")
    return client

def validate_vectors(matrix, expected_rows):
    if not isinstance(matrix, np.ndarray) or matrix.shape != (expected_rows, EMBEDDING_DIM):
        raise RuntimeError("Unexpected embedding dimensions or row count")
    if not np.isfinite(matrix).all() or (expected_rows and np.any(np.linalg.norm(matrix, axis=1) <= 1e-12)):
        raise RuntimeError("Embedding vectors must be finite and nonzero")

def embed_texts(texts, task_type):
    api = require_client()
    all_vectors = []
    for start in range(0, len(texts), 16):
        result = api.models.embed_content(model=EMBEDDING_MODEL, contents=texts[start:start + 16],
            config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=EMBEDDING_DIM,
                http_options=types.HttpOptions(timeout=15000 if task_type == 'RETRIEVAL_QUERY' else 95000,
                                              retry_options=types.HttpRetryOptions(attempts=1))))
        if not result.embeddings:
            raise RuntimeError("Embedding API returned no vectors")
        all_vectors.extend(np.asarray(item.values, dtype=np.float32) for item in result.embeddings)
    matrix = np.asarray(all_vectors, dtype=np.float32).reshape((-1, EMBEDDING_DIM))
    validate_vectors(matrix, len(texts))
    return matrix / np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12)

def split_chunks(text, size=1400, overlap=180):
    return split_passages(text, size, overlap)

def source_files():
    """Only explicit legacy PDFs/managed text are eligible; credential text is excluded."""
    pdfs = [p for p in DOCS_DIR.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"] if DOCS_DIR.exists() else []
    texts = [p for p in TEXT_DIR.iterdir() if p.is_file() and p.suffix.lower() == ".txt"] if TEXT_DIR.exists() else []
    return sorted(pdfs + texts)

def extract_pdf(data):
    if len(data) > MAX_PDF_BYTES or not data.startswith(b"%PDF-"):
        raise ValueError("Choose a valid PDF of at most 10 MiB.")
    try:
        reader = PdfReader(io.BytesIO(data))
        # Public publisher PDFs sometimes use permission flags with an empty
        # reader password. Accept normally readable documents, never guess passwords.
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError("This PDF requires a password. Upload an unlocked copy.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ValueError("PDF files must have at most 300 pages.")
        pages, count = [], 0
        for page in reader.pages:
            text = page.extract_text() or ""
            count += len(text)
            if count > MAX_PDF_TEXT:
                raise ValueError("PDF extracted text exceeds 250,000 characters. Split the document.")
            pages.append(text)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("This PDF could not be read. Use a PDF with selectable text.") from exc
    if len(normalise(" ".join(pages))) < 20:
        raise ValueError("The PDF has no usable selectable text. Scanned PDFs need OCR first.")
    return pages

def source_chunks(document, pages, metadata=None):
    result = []
    metadata = metadata or {}
    for page_num, page_text in enumerate(pages, start=1):
        for index, piece in enumerate(split_chunks(page_text), start=1):
            result.append({"text": piece, "source": document, "page": page_num,
                "section": f"Page {page_num}, passage {index}",
                "version": metadata.get("published_at") or "Publication date not provided",
                "department": "general", **metadata})
    if len(result) > MAX_SOURCE_CHUNKS:
        raise ValueError("This source has too many passages. Split it into smaller documents.")
    return result

def record_chunks(source):
    pages = extract_pdf(source.content) if source.media_type == "application/pdf" else [source.content.decode("utf-8")]
    return source_chunks(source.document, pages, {key: getattr(source, key) for key in
        ("title", "company", "source_url", "published_at", "corpus_type", "department_ids", "visibility")})

def import_legacy_sources():
    """One-time migration; stored DB bytes are authoritative afterward."""
    if os.getenv("EKA_IMPORT_LEGACY", "1") == "0":
        return
    # Idempotent even after an interrupted import: do not skip remaining files
    # merely because the first source has already been committed.
    known = {item['sha256'] for item in store.catalogue()}
    for path in source_files():
        try:
            if path.stat().st_size > MAX_PDF_BYTES:
                continue
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() in known:
                continue
            media_type = "application/pdf" if path.suffix.lower() == ".pdf" else "text/plain"
            if media_type == "application/pdf":
                extract_pdf(data)
            elif not 20 <= len(normalise(data.decode("utf-8"))) <= MAX_TEXT_LENGTH:
                continue
            store.store_source_unindexed(SourceRecord(document=path.name, content=data,
                media_type=media_type, title=path.stem, corpus_type="legacy_import"), actor="migration")
        except DuplicateSourceError:
            pass
        except Exception as exc:
            print("Legacy source skipped:", path.name, type(exc).__name__)

def import_starter_sources():
    if os.getenv("EKA_LOAD_STARTER", "1") == "0":
        return
    default = ROOT.parent / "eka-company-sources" / "manifest.json"
    manifest_path = Path(os.getenv("EKA_STARTER_MANIFEST", str(default))).resolve()
    if not manifest_path.is_file():
        return
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if manifest.get("schema_version") != 1:
        raise ValueError("Unsupported starter manifest")
    known = {item['sha256'] for item in store.catalogue()}
    for item in manifest["sources"]:
        path = (manifest_path.parent / item["file"]).resolve()
        if not path.is_relative_to(manifest_path.parent) or not path.is_file() or path.stat().st_size > MAX_PDF_BYTES:
            raise ValueError("Invalid starter source path")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise ValueError("Starter source checksum differs from the manifest")
        if item["sha256"] in known:
            continue
        record = SourceRecord(document=item["document"], content=data,
            media_type=item["media_type"], title=item["title"], company=item["company"],
            source_url=item["source_url"], published_at=item.get("published_at"),
            retrieved_at=manifest.get("retrieved_at"), corpus_type="public_company_reference")
        record_chunks(record)
        try:
            store.store_source_unindexed(record, actor="starter_import")
        except DuplicateSourceError:
            pass

def rebuild_index():
    global chunks, vectors, index_error, index_retry_at, index_failure_code
    with INDEX_LOCK:
        records = store.load_sources()
        new_chunks = [chunk for source in records for chunk in record_chunks(source)]
        new_vectors = embed_texts([item["text"] for item in new_chunks], "RETRIEVAL_DOCUMENT") if new_chunks else np.empty((0, EMBEDDING_DIM), dtype=np.float32)
        validate_vectors(new_vectors, len(new_chunks))
        fingerprint = {record.document: hashlib.sha256(record.content).hexdigest() for record in records}
        store.replace_index(new_chunks, new_vectors.tolist(), EMBEDDING_MODEL, EMBEDDING_DIM,
                            actor="indexer", expected_sources=fingerprint)
        chunks, vectors, index_error = new_chunks, new_vectors, False
        index_retry_at, index_failure_code = 0.0, None
        return len(chunks)

def ensure_index():
    global index_error, index_retry_at, index_failure_code
    with INDEX_LOCK:
        if restore_snapshot():
            return
        if time.monotonic() < index_retry_at:
            raise RuntimeError('Index retry cooldown is active')
        try:
            rebuild_index()
        except IndexConfigurationError:
            index_error = True
            index_retry_at, index_failure_code = 0.0, 'sources_changed'
            raise
        except Exception as error:
            index_error = True
            index_failure_code = diagnostic('document_index', error, EMBEDDING_MODEL)
            index_retry_at = time.monotonic() + INDEX_RETRY_SECONDS
            raise

def restore_snapshot():
    global chunks, vectors, index_error, index_retry_at, index_failure_code
    snapshot = store.load_snapshot(EMBEDDING_MODEL, EMBEDDING_DIM)
    if snapshot is None:
        return False
    chunks, rows = snapshot
    vectors = np.asarray(rows, dtype=np.float32).reshape((-1, EMBEDDING_DIM))
    index_error = False
    index_retry_at, index_failure_code = 0.0, None
    return True

def schedule_index():
    """Allow one background provider attempt. Request threads keep serving SQLite."""
    global index_retry_at, index_failure_code
    single_flight = BACKGROUND_INDEX
    if client is None or time.monotonic() < index_retry_at or not single_flight.acquire(blocking=False):
        return

    def run():
        try:
            try:
                ensure_index()
            except IndexConfigurationError:
                # An upload committed after the first build took its snapshot.
                ensure_index()
        except Exception:
            # ensure_index records provider diagnostics and the next retry time.
            pass
        finally:
            single_flight.release()

    try:
        threading.Thread(target=run, name='eka-embedding-index', daemon=True).start()
    except RuntimeError:
        single_flight.release()
        index_failure_code = 'worker_unavailable'
        index_retry_at = time.monotonic() + INDEX_RETRY_SECONDS


def saved_passages():
    """Cache real passages from authoritative bytes, independent of embeddings."""
    global plain_cache_key, plain_cache_chunks
    with PASSAGE_LOCK:
        catalogue = store.catalogue()
        key = tuple((item['document'], item['sha256'], item['title'], item['company'],
                     item['source_url'], item['published_at'], item['corpus_type'],
                     tuple(item['department_ids']), item['visibility']) for item in catalogue)
        if key != plain_cache_key:
            actual = [chunk for source in store.load_sources() for chunk in record_chunks(source)]
            plain_cache_key, plain_cache_chunks = key, actual
        return plain_cache_chunks


def retrieval_snapshot(allow_rebuild=True):
    snapshot = store.load_snapshot(EMBEDDING_MODEL, EMBEDDING_DIM)
    if snapshot is not None:
        rows, embeddings = snapshot
        matrix = np.asarray(embeddings, dtype=np.float32).reshape((-1, EMBEDDING_DIM))
        return rows, matrix if client is not None else None
    passages = saved_passages()
    if allow_rebuild and passages:
        schedule_index()
    return passages, None

def append_with_embeddings(record, passages, actor):
    """Return committed semantic counts, or leave the caller to register the bytes for lexical search."""
    global index_retry_at, index_failure_code
    try:
        vectors = embed_texts([item['text'] for item in passages], 'RETRIEVAL_DOCUMENT')
    except Exception as error:
        if provider_reason(error) == 'provider_error' and not isinstance(error, (TimeoutError, ConnectionError, TransportError)):
            raise
        index_failure_code = diagnostic('document_embedding', error, EMBEDDING_MODEL)
        index_retry_at = time.monotonic() + INDEX_RETRY_SECONDS
        return None
    validate_vectors(vectors, len(passages))
    try:
        return store.append_source(record, passages, vectors.tolist(), EMBEDDING_MODEL, EMBEDDING_DIM, actor=actor)
    except IndexConfigurationError:
        # A different process registered a source while the provider was working.
        return None

def ingest_source(title, extension, data, pages, actor=None, company=None, department_ids=None, visibility='private'):
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", title).strip("-_")[:64] or "source"
    document = f"{slug}-{hashlib.sha256(data).hexdigest()[:16]}{extension}"
    ids = normalize_departments(department_ids)
    if visibility not in {'public', 'private'}:
        raise ValueError('Choose public or private source visibility.')
    company = normalise(company) or None
    record = SourceRecord(document=document, content=data, media_type="application/pdf" if extension == ".pdf" else "text/plain",
                          title=title, corpus_type="admin_upload", company=company, department_ids=ids, visibility=visibility)
    added = source_chunks(document, pages, {'title': title, 'company': company, 'department_ids': ids, 'visibility': visibility, 'corpus_type': 'admin_upload'})
    if not added:
        raise HTTPException(422, "This source contains no usable text.")
    try:
        with UPLOAD_LOCK:
            catalogue = store.catalogue()
            digest = hashlib.sha256(data).hexdigest()
            if any(item['sha256'] == digest for item in catalogue):
                raise DuplicateSourceError('Duplicate source bytes')
            counts = None
            if client is not None and (not catalogue or store.load_snapshot(EMBEDDING_MODEL, EMBEDDING_DIM) is not None):
                counts = append_with_embeddings(record, added, actor)
            indexed = counts is not None and restore_snapshot()
            if counts is None:
                counts = store.store_source_unindexed(record, actor=actor)
        if not indexed:
            schedule_index()
        return {"status": "indexed" if indexed else "searchable", "document": document, "added_sections": len(added),
                "indexed_sections": counts["indexed_sections"] if indexed else 0, "documents": counts["documents"]}
    except DuplicateSourceError:
        raise HTTPException(409, "This content already exists in the source catalogue.")
    except Exception as exc:
        print("Source ingestion failed:", type(exc).__name__)
        audit("source.add", actor, "failure")
        raise HTTPException(503, "The source could not be saved. Check database storage and server diagnostics.") from exc

@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if request.url.path.startswith(("/api/admin/", "/api/access/")):
        return JSONResponse({"detail": [{key: value for key, value in item.items() if key not in {"input", "ctx"}} for item in exc.errors()]}, 422)
    return await request_validation_exception_handler(request, exc)

def require_admin(authorization: Optional[str] = Header(default=None)):
    return admin_auth.require(authorization)

def knowledge_principal(authorization=None):
    if not authorization:
        return {'role': 'public', 'department_ids': []}
    try:
        session = admin_auth.require(authorization)
        return {**session, 'role': 'admin', 'department_ids': [key for key, _ in DEPARTMENTS]}
    except HTTPException as error:
        if error.status_code not in {401, 503}:
            raise
    try:
        return reader_auth.require(authorization)
    except HTTPException as error:
        if error.status_code == 503:
            raise HTTPException(401, 'Your knowledge session is invalid. Sign in again.') from error
        raise

def require_knowledge_access(authorization: Optional[str] = Header(default=None)):
    return knowledge_principal(authorization)

def department_scope(value):
    if not value:
        return None
    try:
        return normalize_department(value)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error

def audit(action, actor, outcome):
    try:
        store.audit_event(action, actor, outcome)
    except Exception:
        print("Audit write failed:", action)

@app.post("/api/admin/login")
def admin_login(body: AdminLogin, request: Request):
    try:
        result = admin_auth.login(body.username, body.password, request.client.host if request.client else "unknown")
    except HTTPException:
        audit("admin.login", None, "denied")
        raise
    audit("admin.login", result["username"], "success")
    return result

@app.get("/api/admin/session")
def admin_session(session=Depends(require_admin)):
    return session

@app.post("/api/admin/logout")
def admin_logout(authorization: Optional[str] = Header(default=None)):
    session = admin_auth.require(authorization)
    result = admin_auth.logout(authorization)
    audit("admin.logout", session["username"], "success")
    return result

@app.get("/api/admin/audit")
def admin_audit(session=Depends(require_admin)):
    return {"events": store.recent_audit(50)}

@app.post('/api/access/login')
def reader_login(body: AdminLogin, request: Request):
    try:
        result = reader_auth.login(body.username, body.password, request.client.host if request.client else 'unknown')
    except HTTPException:
        audit('reader.login', None, 'denied')
        raise
    audit('reader.login', result['username'], 'success')
    return result

@app.get('/api/access/session')
def reader_session(authorization: Optional[str] = Header(default=None)):
    return reader_auth.require(authorization)

@app.post('/api/access/logout')
def reader_logout(authorization: Optional[str] = Header(default=None)):
    session = reader_auth.require(authorization)
    result = reader_auth.logout(authorization)
    audit('reader.logout', session['username'], 'success')
    return result

@app.get('/api/departments')
def departments(principal=Depends(require_knowledge_access)):
    return {'departments': [{'id': key, 'name': name} for key, name in DEPARTMENTS],
            'access': {'reader_login_enabled': bool(reader_auth.accounts), 'authenticated': principal['role'] != 'public',
                       'role': principal['role'], 'department_ids': principal['department_ids']}}

@app.post('/api/admin/sources/metadata')
def update_source_metadata(body: SourceMetadata, session=Depends(require_admin)):
    changes = body.model_dump(exclude_unset=True)
    document = changes.pop('document')
    try:
        item = store.update_metadata(document, changes, session['username'])
        return {'status': 'updated', 'document': document, 'catalogue': [item]}
    except KeyError as error:
        raise HTTPException(404, 'Source not found.') from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error

@app.post("/api/admin/sources/pdf")
async def admin_pdf(file: UploadFile = File(...), company: Optional[str] = Form(default=None, max_length=200),
                    title: Optional[str] = Form(default=None, max_length=120), department_ids: str = Form(default='general', max_length=300),
                    visibility: str = Form(default='private'), session=Depends(require_admin)):
    try:
        name = file.filename or ""
        if not name.lower().endswith(".pdf") or any(char in name for char in ("/", "\\", "\x00")) or any(ord(char) < 32 for char in name):
            raise HTTPException(422, "Choose a PDF with a valid filename.")
        data = await file.read(MAX_PDF_BYTES + 1)
        if len(data) > MAX_PDF_BYTES:
            raise HTTPException(413, "PDF files must be at most 10 MiB.")
        try:
            pages = await run_in_threadpool(extract_pdf, data)
            source_title = normalise(title) if title else Path(name).stem
            if not 3 <= len(source_title) <= 120:
                raise ValueError('Use a source title of 3–120 characters.')
            ids = normalize_departments([part.strip() for part in department_ids.split(',')])
            return await run_in_threadpool(ingest_source, source_title, ".pdf", data, pages, session["username"], company, ids, visibility)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    finally:
        await file.close()

@app.post("/api/admin/sources/text")
def admin_text(body: TextSource, session=Depends(require_admin)):
    title, text = normalise(body.title), normalise(body.text)
    if len(title) < 3 or len(text) < 20:
        raise HTTPException(422, "Use a title of at least 3 characters and text of at least 20 characters.")
    try:
        if len(text) > MAX_TEXT_LENGTH:
            raise ValueError('Normalized text exceeds the 200,000 character limit.')
        return ingest_source(title, ".txt", text.encode("utf-8"), [text], session["username"], body.company, body.department_ids, body.visibility)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

@app.get("/api/documents")
def documents(department: Optional[str] = None, principal=Depends(require_knowledge_access)):
    selected_department = department_scope(department)
    catalogue = [item for item in store.catalogue() if accessible_source(item, principal, selected_department)]
    for item in catalogue:
        item['accessible'] = True
    # Metadata browsing must still work when Gemini is not configured or indexing is pending.
    compatible = store.load_snapshot(EMBEDDING_MODEL, EMBEDDING_DIM) is not None
    searchable = [item for item in saved_passages() if accessible_source(item, principal, selected_department)]
    section_counts = {}
    for item in searchable:
        section_counts[item['source']] = section_counts.get(item['source'], 0) + 1
    if not compatible:
        for item in catalogue:
            item['sections'] = section_counts.get(item['document'], 0)
            item["status"] = "searchable" if item['sections'] else "pending"
    available = [item for item in catalogue if item['document'] in section_counts]
    indexed = [item for item in catalogue if compatible and item["status"] == "indexed"]
    mode = ('hybrid' if compatible and client is not None else 'lexical') if searchable else 'unavailable'
    return {"documents": [item["document"] for item in available], "catalogue": catalogue,
            "companies": sorted({item["company"] for item in available if item["company"]}),
            "retrieval_mode": mode, "searchable_sections": len(searchable), "searchable_documents": len(section_counts),
            "database": {"engine": "sqlite", "sources": len(catalogue), "chunks": sum(item['sections'] for item in indexed) if compatible else 0},
            'departments': [{'id': key, 'name': name} for key, name in DEPARTMENTS],
            'access': {'role': principal['role'], 'authenticated': principal['role'] != 'public',
                       'department_ids': principal['department_ids'], 'reader_login_enabled': bool(reader_auth.accounts)}}

@app.on_event("startup")
def startup():
    import_legacy_sources()
    import_starter_sources()
    # Persisted vectors load locally. A new, nonempty corpus is searchable from
    # its stored passages even while a remote embedding service is waking up.
    if not restore_snapshot() and store.counts()['documents']:
        schedule_index()

@app.get("/api/health")
def health(principal=Depends(require_knowledge_access)):
    compatible = store.load_snapshot(EMBEDDING_MODEL, EMBEDDING_DIM) is not None
    catalogue = [item for item in store.catalogue() if accessible_source(item, principal)]
    indexed = [item for item in catalogue if compatible and item["status"] == "indexed"]
    searchable = [item for item in saved_passages() if accessible_source(item, principal)]
    searchable_documents = len({item['source'] for item in searchable})
    mode = ('hybrid' if compatible and client is not None else 'lexical') if searchable else 'unavailable'
    embedding_status = 'ready' if indexed else ('not_configured' if client is None else 'pending')
    if searchable and not compatible:
        schedule_index()
    return {"status": "ok" if searchable else "index_pending",
            "indexed_sections": sum(item['sections'] for item in indexed) if compatible else 0,
            "documents": len(indexed), "embedding_model": EMBEDDING_MODEL, "generation_model": GENERATION_MODEL, 'kaizen_model': KAIZEN_MODEL, 'kaizen_research_provider': KAIZEN_RESEARCH_PROVIDER,
            "database": {"engine": "sqlite", "sources": len(catalogue)},
            "retrieval_mode": mode, "embedding_status": embedding_status,
            "searchable_sections": len(searchable), "searchable_documents": searchable_documents,
            "index_service_error": index_failure_code if searchable and not compatible else None,
            "corpus_types": sorted({item["corpus_type"] for item in catalogue})}

@app.post("/api/admin/reindex")
def admin_reindex(x_admin_key: Optional[str] = Header(default=None)):
    global plain_cache_key
    expected = os.getenv("ADMIN_API_KEY")
    if not expected or not x_admin_key or not hmac.compare_digest(hashlib.sha256(expected.encode()).digest(), hashlib.sha256(x_admin_key.encode()).digest()):
        raise HTTPException(403, "Forbidden")
    if client is None:
        with PASSAGE_LOCK:
            plain_cache_key = None
            passages = saved_passages()
        snapshot = store.load_snapshot(EMBEDDING_MODEL, EMBEDDING_DIM)
        return {"status": "searchable" if passages else "empty", "retrieval_mode": "lexical" if passages else "unavailable",
                "searchable_sections": len(passages), "indexed_sections": len(snapshot[0]) if snapshot else 0,
                "documents": len({item['source'] for item in passages})}
    try:
        count = rebuild_index()
    except Exception as error:
        diagnostic('admin_reindex', error, EMBEDDING_MODEL)
        raise HTTPException(503, 'The embedding index could not be rebuilt. Stored source passages remain available for document search.') from error
    return {"status": "reindexed", "indexed_sections": count, "documents": len(set(item["source"] for item in chunks))}

def refusal(reason, sources=None, suggestions=None, company=None, department=None, service_error=None, validation_error=None, model_used=None, retrieval_mode=None, missing_information=None, query_understanding=None, context_complete=None):
    messages = {
        "empty_knowledge_base": "I don't have any accessible documents in this workspace yet. Ask an administrator to add documents, or choose another department.",
        "index_unavailable": "The source database is available, but its search index is not ready. Ask an administrator to check indexing and Gemini settings.",
        "embedding_error": "I couldn't search the sources right now. Please try again shortly.",
        "generation_error": "I found related passages, but couldn't prepare a reliable answer. Please retry.",
        "unknown_company": "I don't have accessible documents for this company. Choose an available company or add its documents.",
        "insufficient_evidence": "I couldn't find an answer to that in the available documents. You can give me a little more context, ask about a related topic, or add a document with that information.",
        "invalid_evidence": "I couldn't match the answer to its cited source passages. Please review the related sources or retry.",
    }
    message = messages.get(reason, messages["insufficient_evidence"])
    if reason == 'insufficient_evidence' and missing_information:
        message = "I couldn't find the information needed to answer that in the documents I checked.\n\nMissing information: " + missing_information + "\n\nYou can clarify what you mean or add a document with that detail."
    return ChatResponse(answer=message, grounded=False,
                        refusal_reason=reason, sources=sources or [], suggested_questions=suggestions or [], scope=company,
                        department_scope=department, service_error=service_error,
                        validation_error=validation_error, model_used=model_used, retrieval_mode=retrieval_mode,
                        query_understanding=query_understanding, context_complete=context_complete)

@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest, principal=Depends(require_knowledge_access)):
    started = time.monotonic()
    company = req.company.strip() if req.company else None
    department = department_scope(req.department)
    search_question, history = question_context(req.question, [item.model_dump() for item in req.history])
    turn = conversation_turn(req.question, history)
    document_question = req.question
    if turn and turn.get('answer'):
        return ChatResponse(answer=turn['answer'], grounded=False, sources=[],
                            answer_method=turn['answer_method'], scope=company, department_scope=department)
    if turn and turn.get('action') == 'repeat':
        document_question = turn['question']
        search_question, history = question_context(document_question, [{'question': item} for item in turn['history']])
    try:
        local_chunks, local_vectors = retrieval_snapshot(allow_rebuild=False)
    except Exception:
        return refusal("index_unavailable", company=company, department=department)
    eligible = [index for index, item in enumerate(local_chunks) if accessible_source(item, principal, department)]
    local_chunks = [local_chunks[index] for index in eligible]
    local_vectors = local_vectors[eligible] if local_vectors is not None else None
    if not local_chunks:
        return refusal("empty_knowledge_base", company=company, department=department)
    if company and not any((item.get("company") or "").casefold() == company.casefold() for item in local_chunks):
        return refusal("unknown_company", company=company, department=department)
    if company:
        eligible = [index for index, item in enumerate(local_chunks) if (item.get('company') or '').casefold() == company.casefold()]
        local_chunks = [local_chunks[index] for index in eligible]
        local_vectors = local_vectors[eligible] if local_vectors is not None else None
    mode = 'lexical'
    understanding, context_complete, plan_failure = 'basic', None, None
    hits = lexical_rank(search_question, local_chunks, req.top_k or TOP_K)
    # Query interpretation sees only source material this principal may read.
    # Its rewrites are context; only original passages can support an answer.
    try:
        plan = plan_conversation(require_client(), document_question, local_chunks, history,
                                 GENERATION_MODEL, timeout_ms=18000, limit=req.top_k or TOP_K)
        understanding, context_complete = 'model', plan['context_complete']
        if plan['action'] == 'conversation':
            return ChatResponse(answer=plan['answer'], grounded=False, sources=[],
                answer_method='conversation', model_used=plan['model_used'], scope=company,
                department_scope=department, query_understanding=understanding, context_complete=context_complete)
        if plan['action'] == 'clarify':
            return ChatResponse(answer=plan['clarification'], grounded=False, sources=[],
                answer_method='clarification', model_used=plan['model_used'], scope=company,
                department_scope=department, query_understanding=understanding, context_complete=context_complete)
        search_question = plan['standalone_question'] + '\nSearch terms: ' + ' '.join(plan['search_terms'])
        if plan['selected_passages']:
            hits = [{'chunk': item, 'semantic_score': None, 'lexical_score': None} for item in plan['selected_passages']]
            mode = 'document_context'
        else:
            hits = lexical_rank(search_question, local_chunks, req.top_k or TOP_K)
    except Exception as error:
        plan_failure = diagnostic('conversation_planning', error, GENERATION_MODEL)
    provider_blocked = plan_failure in {'quota_exhausted', 'provider_access_denied', 'provider_not_configured'}
    if mode != 'document_context' and local_vectors is not None and not provider_blocked:
        try:
            query = embed_texts([search_question], "RETRIEVAL_QUERY")[0]
            hits = hybrid_rank(search_question, local_chunks, local_vectors @ query, req.top_k or TOP_K, minimum=MIN_SCORE)
            mode = 'hybrid'
        except Exception as error:
            diagnostic('query_embedding', error, EMBEDDING_MODEL)
            hits = lexical_rank(search_question, local_chunks, req.top_k or TOP_K)
    if not hits:
        reason = 'generation_error' if plan_failure in {'quota_exhausted', 'provider_access_denied', 'provider_unavailable'} else 'insufficient_evidence'
        return refusal(reason, company=company, department=department, retrieval_mode=mode,
            service_error=plan_failure if reason == 'generation_error' else None,
            suggestions=source_questions(local_chunks, company), query_understanding=understanding,
            context_complete=context_complete)
    selected = [hit["chunk"] for hit in hits]
    sources = [Source(document=item["source"], page=item["page"], section=item["section"],
        version=item.get("version") or "Publication date not provided", relevance=round(hit["semantic_score"], 4) if hit['semantic_score'] is not None else None,
        excerpt=item["text"], department_ids=list(item.get('department_ids') or ['general']), visibility=item.get('visibility', 'private'),
        **{key: item.get(key) for key in ("title", "company", "source_url", "published_at", "corpus_type")})
        for hit in hits for item in [hit["chunk"]]]
    suggestions = source_questions(selected, company)

    def literal_recovery(reason, service_error=None):
        excerpt = source_excerpt_answer(document_question, selected, history, search_question)
        if not excerpt:
            return None
        # Discard the generated body entirely. Only separately reconstructed,
        # validated literal source text reaches this response.
        return ChatResponse(answer=excerpt['answer'], grounded=True, sources=sources,
            suggested_questions=suggestions, scope=company, department_scope=department,
            retrieval_mode=mode, answer_method='source_excerpt', model_used=None,
            recovery_reason=reason, service_error=service_error,
            query_understanding=understanding, context_complete=context_complete)

    def answer_without_provider(reason):
        recovered = literal_recovery(reason, reason)
        if recovered:
            return recovered
        local_only = reason == 'provider_not_configured'
        response = refusal('insufficient_evidence' if local_only else 'generation_error',
                           sources, suggestions, company, department,
                           service_error=None if local_only else reason, retrieval_mode=mode,
                           query_understanding=understanding, context_complete=context_complete)
        related = related_source_excerpts(document_question, selected)
        if related:
            response.answer = ("I found related material, but these passages do not establish the answer to your question."
                               "\n\nRelated passages\n\n" + '\n\n'.join(
                                   '“' + item['quote'] + '” [' + item['source_id'] + ']' for item in related))
        response.recovery_reason = reason
        return response

    if provider_blocked:
        return answer_without_provider(plan_failure)

    try:
        # Both possible generation attempts share the remaining request budget.
        remaining_ms = int((110 - (time.monotonic() - started)) * 1000)
        if remaining_ms < 2000:
            raise TimeoutError('Chat request budget exhausted')
        result, model_used = generate_structured(bounded_client(require_client(), min(45000, remaining_ms // 2)),
            answer_prompt(document_question, selected, company, history, department, lookup_question=search_question), answer_schema(search_question, selected), GENERATION_MODEL)
    except Exception as error:
        failure = diagnostic('generation_failed', error, GENERATION_MODEL)
        local_error = isinstance(error, (TypeError, ValueError, AttributeError, KeyError))
        attempted = failure != 'provider_error' or (not local_error and (
            bool(getattr(error, '_eka_model_used', None)) or isinstance(error, TimeoutError)))
        if attempted:
            return answer_without_provider(failure)
        return refusal("generation_error", sources, suggestions, company, department, failure, retrieval_mode=mode,
                       query_understanding=understanding, context_complete=context_complete)
    try:
        decision = validate_answer(result.text or "", selected, search_question)
    except (ValueError, TypeError) as error:
        reason = error.reason if isinstance(error, AnswerIntegrityError) else 'invalid_answer_json'
        print(json.dumps({'operation': 'answer_validation', 'reason': reason}))
        recovered = literal_recovery(reason)
        if recovered:
            return recovered
        return refusal("invalid_evidence", sources, suggestions, company, department,
                       validation_error=reason, model_used=model_used, retrieval_mode=mode,
                       query_understanding=understanding, context_complete=context_complete)
    if not decision["supported"]:
        recovered = literal_recovery(decision['reason']) if excerpt_topic(document_question, history) else None
        if recovered:
            return recovered
        return refusal("insufficient_evidence", sources, suggestions, company, department, retrieval_mode=mode,
                       missing_information=decision.get('missing_information'), model_used=model_used,
                       query_understanding=understanding, context_complete=context_complete)
    return ChatResponse(answer=decision["answer"], grounded=True, sources=sources,
                        suggested_questions=suggestions, scope=company, department_scope=department, model_used=model_used, retrieval_mode=mode, answer_method='model',
                        query_understanding=understanding, context_complete=context_complete)


def require_kaizen_budget(principal):
    """Cap expensive research across the process; public requests share only global cap."""
    now = time.monotonic()
    with KAIZEN_RATE_LOCK:
        while KAIZEN_GLOBAL_ATTEMPTS and KAIZEN_GLOBAL_ATTEMPTS[0] <= now - 600:
            KAIZEN_GLOBAL_ATTEMPTS.popleft()
        if len(KAIZEN_GLOBAL_ATTEMPTS) >= 20:
            wait = max(1, int(600 - (now - KAIZEN_GLOBAL_ATTEMPTS[0])) + 1)
            raise HTTPException(429, 'Research capacity is temporarily limited. Wait and retry.', headers={'Retry-After': str(wait)})
        # A proxy peer IP can represent many unrelated visitors. Authenticated
        # account identity is stable across tokens; anonymous traffic uses no
        # fabricated device identity or restrictive shared-IP bucket.
        if principal['role'] != 'public':
            key = hashlib.sha256((principal['role'] + ':' + principal.get('username', '')).encode()).digest()
            bucket = KAIZEN_PRINCIPAL_ATTEMPTS.pop(key, deque())
            while bucket and bucket[0] <= now - 300:
                bucket.popleft()
            KAIZEN_PRINCIPAL_ATTEMPTS[key] = bucket
            if len(bucket) >= 3:
                wait = max(1, int(300 - (now - bucket[0])) + 1)
                raise HTTPException(429, 'You have reached the short-term research limit. Wait and retry.', headers={'Retry-After': str(wait)})
            bucket.append(now)
            while len(KAIZEN_PRINCIPAL_ATTEMPTS) > 1024:
                KAIZEN_PRINCIPAL_ATTEMPTS.popitem(last=False)
        KAIZEN_GLOBAL_ATTEMPTS.append(now)


@app.post('/api/kaizen')
def kaizen(req: KaizenRequest, principal=Depends(require_knowledge_access)):
    department = department_scope(req.department)
    company = req.company.strip()
    history = [item.model_dump() for item in req.history]
    catalogue = [item for item in store.catalogue() if accessible_source(item, principal, department)
                 and (item.get('company') or '').casefold() == company.casefold()]
    # Unknown/inaccessible companies get the same refusal. No hidden names,
    # excerpts, registry differences or provider requests reveal private sources.
    if not catalogue:
        result = run_kaizen(None, [], [], company, req.question, history, KAIZEN_MODEL, research_mode=KAIZEN_RESEARCH_PROVIDER)
        result['department_scope'] = department
        return result
    try:
        snapshot_chunks, snapshot_vectors = retrieval_snapshot()
    except Exception:
        result = run_kaizen(None, catalogue, [], company, req.question, history, KAIZEN_MODEL, research_mode=KAIZEN_RESEARCH_PROVIDER)
        result.update(status='error', refusal_reason='index_unavailable', department_scope=department,
                      executive_summary='The accessible company sources are saved, but their search index is not ready. Retry after indexing is available.')
        return result
    permitted_documents = {item['document'] for item in catalogue}
    scoped_chunks = [item for item in snapshot_chunks if item['source'] in permitted_documents
                     and accessible_source(item, principal, department)
                     and (item.get('company') or '').casefold() == company.casefold()]
    if not scoped_chunks or client is None:
        result = run_kaizen(None, catalogue, scoped_chunks, company, req.question, history, KAIZEN_MODEL, research_mode=KAIZEN_RESEARCH_PROVIDER)
        result['department_scope'] = department
        return result
    if not KAIZEN_CONCURRENCY.acquire(blocking=False):
        raise HTTPException(429, 'Two research analyses are already running. Wait and retry.', headers={'Retry-After': '30'})
    try:
        require_kaizen_budget(principal)
        result = run_kaizen(client, catalogue, scoped_chunks, company, req.question, history, KAIZEN_MODEL, research_mode=KAIZEN_RESEARCH_PROVIDER)
        result['department_scope'] = department
        result['retrieval_mode'] = 'hybrid' if snapshot_vectors is not None else 'lexical'
        return result
    finally:
        KAIZEN_CONCURRENCY.release()
