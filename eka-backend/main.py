"""EKA API: durable source storage, scoped hybrid retrieval, evidence-first answers."""
import os
import re
import json
import hashlib
import hmac
import io
import threading
from pathlib import Path
from typing import Optional

import numpy as np
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, UploadFile, File, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from starlette.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from pypdf import PdfReader
from google import genai
from google.genai import types
from admin_security import AdminAuth, SourceBodyGuard, AdminNoStore
from knowledge_store import KnowledgeStore, SourceRecord, DuplicateSourceError
from retrieval import normalise, split_passages, hybrid_rank, source_questions
from answering import ANSWER_SCHEMA, answer_prompt, validate_answer

load_dotenv()
ROOT = Path(__file__).resolve().parent
DOCS_DIR = Path(os.getenv("EIS_DOCS_DIR", str(ROOT)))
TEXT_DIR = DOCS_DIR / "eka_text_sources"
INDEX_DIR = Path(os.getenv("EIS_INDEX_DIR", str(ROOT / "data")))
DATABASE_PATH = Path(os.getenv("EIS_DATABASE_PATH", str(INDEX_DIR / "eka.sqlite3")))
INDEX_LOCK = threading.RLock()
MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 300
MAX_PDF_TEXT = 250_000
MAX_TEXT_LENGTH = 200_000
MAX_SOURCE_CHUNKS = 500
EMBEDDING_MODEL = os.getenv("EIS_EMBEDDING_MODEL", "gemini-embedding-001")
EMBEDDING_DIM = int(os.getenv("EIS_EMBEDDING_DIM", "768"))
GENERATION_MODEL = os.getenv("GEMINI_GENERATION_MODEL", "gemini-3.5-flash-lite")
MIN_SCORE = float(os.getenv("EIS_MIN_RELEVANCE", "0.45"))
TOP_K = int(os.getenv("EIS_TOP_K", "5"))
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None
store = KnowledgeStore(DATABASE_PATH)
chunks, vectors = [], None
index_error = False

app = FastAPI(title="EKA — Enterprise Knowledge Assistant", version="3.0.0")
admin_auth = AdminAuth()
app.add_middleware(SourceBodyGuard, auth=admin_auth)
app.add_middleware(AdminNoStore)
origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if x.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False,
                   allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["*"])

class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    top_k: Optional[int] = Field(default=None, ge=1, le=10)
    department: Optional[str] = None
    company: Optional[str] = Field(default=None, max_length=200)

class Source(BaseModel):
    document: str
    page: int
    section: str
    version: str
    relevance: float
    excerpt: str
    title: Optional[str] = None
    company: Optional[str] = None
    source_url: Optional[str] = None
    published_at: Optional[str] = None
    corpus_type: Optional[str] = None

class ChatResponse(BaseModel):
    answer: str
    grounded: bool
    refusal_reason: Optional[str] = None
    sources: list[Source]
    suggested_questions: list[str] = []
    scope: Optional[str] = None

class AdminLogin(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)

class TextSource(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    text: str = Field(min_length=20, max_length=MAX_TEXT_LENGTH)

def require_client():
    if client is None:
        raise RuntimeError("GEMINI_API_KEY is not configured")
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
            config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=EMBEDDING_DIM))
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
        ("title", "company", "source_url", "published_at", "corpus_type")})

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
    for item in manifest["sources"]:
        path = (manifest_path.parent / item["file"]).resolve()
        if not path.is_relative_to(manifest_path.parent) or not path.is_file() or path.stat().st_size > MAX_PDF_BYTES:
            raise ValueError("Invalid starter source path")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise ValueError("Starter source checksum differs from the manifest")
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
    global chunks, vectors, index_error
    with INDEX_LOCK:
        records = store.load_sources()
        new_chunks = [chunk for source in records for chunk in record_chunks(source)]
        new_vectors = embed_texts([item["text"] for item in new_chunks], "RETRIEVAL_DOCUMENT") if new_chunks else np.empty((0, EMBEDDING_DIM), dtype=np.float32)
        validate_vectors(new_vectors, len(new_chunks))
        store.replace_index(new_chunks, new_vectors.tolist(), EMBEDDING_MODEL, EMBEDDING_DIM, actor="indexer")
        chunks, vectors, index_error = new_chunks, new_vectors, False
        return len(chunks)

def ensure_index():
    global chunks, vectors, index_error
    with INDEX_LOCK:
        snapshot = store.load_snapshot(EMBEDDING_MODEL, EMBEDDING_DIM)
        if snapshot is not None:
            chunks, rows = snapshot
            vectors = np.asarray(rows, dtype=np.float32).reshape((-1, EMBEDDING_DIM))
            index_error = False
            return
        try:
            rebuild_index()
        except Exception:
            index_error = True
            raise

def index_snapshot():
    with INDEX_LOCK:
        ensure_index()
        return chunks, vectors

def ingest_source(title, extension, data, pages, actor=None):
    global chunks, vectors
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", title).strip("-_")[:64] or "source"
    document = f"{slug}-{hashlib.sha256(data).hexdigest()[:16]}{extension}"
    record = SourceRecord(document=document, content=data, media_type="application/pdf" if extension == ".pdf" else "text/plain",
                          title=title, corpus_type="admin_upload")
    added = source_chunks(document, pages)
    if not added:
        raise HTTPException(422, "This source contains no usable text.")
    with INDEX_LOCK:
        try:
            ensure_index()
            new_vectors = embed_texts([item["text"] for item in added], "RETRIEVAL_DOCUMENT")
            validate_vectors(new_vectors, len(added))
            counts = store.append_source(record, added, new_vectors.tolist(), EMBEDDING_MODEL, EMBEDDING_DIM, actor=actor)
            ensure_index()
            return {"status": "indexed", "document": document, "added_sections": len(added),
                    "indexed_sections": counts["indexed_sections"], "documents": len(set(item["source"] for item in chunks))}
        except DuplicateSourceError:
            raise HTTPException(409, "This content already exists in the source catalogue.")
        except HTTPException:
            raise
        except Exception as exc:
            print("Source indexing failed:", type(exc).__name__)
            audit("source.add", actor, "failure")
            raise HTTPException(503, "The source could not be indexed. Check database storage and Gemini settings.") from exc

@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/api/admin/"):
        return JSONResponse({"detail": [{key: value for key, value in item.items() if key not in {"input", "ctx"}} for item in exc.errors()]}, 422)
    return await request_validation_exception_handler(request, exc)

def require_admin(authorization: Optional[str] = Header(default=None)):
    return admin_auth.require(authorization)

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

@app.post("/api/admin/sources/pdf")
async def admin_pdf(file: UploadFile = File(...), session=Depends(require_admin)):
    try:
        name = file.filename or ""
        if not name.lower().endswith(".pdf") or any(char in name for char in ("/", "\\", "\x00")) or any(ord(char) < 32 for char in name):
            raise HTTPException(422, "Choose a PDF with a valid filename.")
        data = await file.read(MAX_PDF_BYTES + 1)
        if len(data) > MAX_PDF_BYTES:
            raise HTTPException(413, "PDF files must be at most 10 MiB.")
        try:
            pages = await run_in_threadpool(extract_pdf, data)
            return await run_in_threadpool(ingest_source, Path(name).stem, ".pdf", data, pages, session["username"])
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
        return ingest_source(title, ".txt", text.encode("utf-8"), [text], session["username"])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

@app.get("/api/documents")
def documents():
    catalogue = store.catalogue()
    # Metadata browsing must still work when Gemini is not configured or indexing is pending.
    compatible = store.load_snapshot(EMBEDDING_MODEL, EMBEDDING_DIM) is not None
    if not compatible:
        for item in catalogue:
            item["status"] = "pending"
    indexed = [item for item in catalogue if item["status"] == "indexed"]
    return {"documents": [item["document"] for item in indexed], "catalogue": catalogue,
            "companies": sorted({item["company"] for item in indexed if item["company"]}),
            "database": {"engine": "sqlite", "sources": len(catalogue), "chunks": store.counts()["indexed_sections"] if compatible else 0}}

@app.on_event("startup")
def startup():
    import_legacy_sources()
    import_starter_sources()
    try:
        ensure_index()
    except Exception as exc:
        print("Index pending:", type(exc).__name__)

@app.get("/api/health")
def health():
    compatible = store.load_snapshot(EMBEDDING_MODEL, EMBEDDING_DIM) is not None
    catalogue = store.catalogue()
    indexed = [item for item in catalogue if compatible and item["status"] == "indexed"]
    return {"status": "ok" if compatible else "index_pending",
            "indexed_sections": store.counts()["indexed_sections"] if compatible else 0,
            "documents": len(indexed), "embedding_model": EMBEDDING_MODEL, "generation_model": GENERATION_MODEL,
            "database": {"engine": "sqlite", "sources": len(catalogue)},
            "corpus_types": sorted({item["corpus_type"] for item in catalogue})}

@app.post("/api/admin/reindex")
def admin_reindex(x_admin_key: Optional[str] = Header(default=None)):
    expected = os.getenv("ADMIN_API_KEY")
    if not expected or not x_admin_key or not hmac.compare_digest(hashlib.sha256(expected.encode()).digest(), hashlib.sha256(x_admin_key.encode()).digest()):
        raise HTTPException(403, "Forbidden")
    count = rebuild_index()
    return {"status": "reindexed", "indexed_sections": count, "documents": len(set(item["source"] for item in chunks))}

def refusal(reason, sources=None, suggestions=None, company=None):
    messages = {
        "empty_knowledge_base": "There are no indexed sources yet. Ask an administrator to add documents.",
        "index_unavailable": "The source database is available, but its search index is not ready. Ask an administrator to check indexing and Gemini settings.",
        "embedding_error": "I couldn't search the sources right now. Please try again shortly.",
        "generation_error": "I found related passages, but couldn't prepare a reliable answer. Please retry.",
        "unknown_company": "No indexed sources match this company. Choose an available company or add its documents.",
        "insufficient_evidence": "The available sources don't contain enough information to answer this question. Try a question about a covered topic, or add a document containing the missing detail.",
        "invalid_evidence": "I couldn't match the answer to its cited source passages. Please review the related sources or retry.",
    }
    return ChatResponse(answer=messages.get(reason, messages["insufficient_evidence"]), grounded=False,
                        refusal_reason=reason, sources=sources or [], suggested_questions=suggestions or [], scope=company)

@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    company = req.company.strip() if req.company else None
    try:
        local_chunks, local_vectors = index_snapshot()
    except Exception:
        return refusal("index_unavailable", company=company)
    if not local_chunks:
        return refusal("empty_knowledge_base", company=company)
    if company and not any((item.get("company") or "").casefold() == company.casefold() for item in local_chunks):
        return refusal("unknown_company", company=company)
    try:
        query = embed_texts([req.question], "RETRIEVAL_QUERY")[0]
    except Exception:
        return refusal("embedding_error", company=company)
    hits = hybrid_rank(req.question, local_chunks, local_vectors @ query, req.top_k or TOP_K, company, MIN_SCORE)
    if not hits:
        return refusal("insufficient_evidence", company=company)
    selected = [hit["chunk"] for hit in hits]
    sources = [Source(document=item["source"], page=item["page"], section=item["section"],
        version=item.get("version") or "Publication date not provided", relevance=round(hit["semantic_score"], 4),
        excerpt=item["text"], **{key: item.get(key) for key in ("title", "company", "source_url", "published_at", "corpus_type")})
        for hit in hits for item in [hit["chunk"]]]
    suggestions = source_questions(selected, company)
    try:
        result = require_client().models.generate_content(model=GENERATION_MODEL,
            contents=answer_prompt(req.question, selected, company),
            config=types.GenerateContentConfig(temperature=0, response_mime_type="application/json", response_schema=ANSWER_SCHEMA))
        decision = validate_answer(result.text or "", selected)
    except ValueError:
        return refusal("invalid_evidence", sources, suggestions, company)
    except Exception:
        return refusal("generation_error", sources, suggestions, company)
    if not decision["supported"]:
        return refusal("insufficient_evidence", sources, suggestions, company)
    return ChatResponse(answer=decision["answer"], grounded=True, sources=sources,
                        suggested_questions=suggestions, scope=company)
