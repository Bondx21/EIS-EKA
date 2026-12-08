import hashlib
import importlib
import io
import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from admin_security import make_password_hash
from knowledge_store import KnowledgeStore, SourceRecord

PASSWORD = "testing-admin-password"


@pytest.fixture(scope="session")
def password_hash():
    return make_password_hash(PASSWORD)


@pytest.fixture
def api(tmp_path, monkeypatch, password_hash):
    monkeypatch.setenv("ADMIN_USERNAME", "test-admin")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", password_hash)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("EIS_DOCS_DIR", str(tmp_path / "documents"))
    monkeypatch.setenv("EIS_INDEX_DIR", str(tmp_path / "index"))
    monkeypatch.setenv("EIS_DATABASE_PATH", str(tmp_path / "data" / "knowledge.sqlite3"))
    monkeypatch.setenv("EKA_LOAD_STARTER", "0")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173")
    monkeypatch.setenv("ADMIN_API_KEY", "test-legacy-key")
    monkeypatch.setenv('READER_ACCOUNTS_JSON', '[]')
    monkeypatch.setenv('GEMINI_KAIZEN_MODEL', 'gemini-3.1-flash-lite')
    (tmp_path / "documents").mkdir()
    import main
    main = importlib.reload(main)
    monkeypatch.setattr(main, "client", object())

    def embeddings(texts, task_type):
        matrix = np.zeros((len(texts), main.EMBEDDING_DIM), dtype=np.float32)
        matrix[:, 0] = 1.0
        return matrix

    monkeypatch.setattr(main, "embed_texts", embeddings)
    with TestClient(main.app) as client:
        login = client.post("/api/admin/login", json={"username": "test-admin", "password": PASSWORD})
        assert login.status_code == 200
        auth = {"Authorization": "Bearer " + login.json()["access_token"]}
        yield SimpleNamespace(client=client, main=main, auth=auth, token=login.json()["access_token"], monkeypatch=monkeypatch)


def pdf_bytes(text="Operators must inspect the safety guard before starting this machine.", blank=False, pages=1, encrypted=False):
    writer = PdfWriter()
    for _ in range(pages):
        page = writer.add_blank_page(width=612, height=792)
        if not blank:
            font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
            page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
            content = DecodedStreamObject()
            content.set_data(f"BT /F1 12 Tf 72 700 Td ({text}) Tj ET".encode())
            page[NameObject("/Contents")] = writer._add_object(content)
    if encrypted:
        writer.encrypt("locked-password")
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


def add_text(api, title="Safety policy", text="Workers must wear safety glasses when operating production machinery."):
    return api.client.post("/api/admin/sources/text", headers=api.auth, json={"title": title, "text": text})


def test_login_and_session_contract(api):
    session = api.client.get("/api/admin/session", headers=api.auth)
    assert session.status_code == 200
    assert session.json()["username"] == "test-admin"
    assert session.json()["expires_at"].endswith("+00:00")
    assert session.headers["cache-control"] == "no-store"
    assert not api.main.admin_auth.sessions.get(api.token)


def test_wrong_credentials_and_throttle(api):
    for _ in range(4):
        response = api.client.post("/api/admin/login", json={"username": "wrong-id", "password": PASSWORD})
        assert response.status_code == 401
    response = api.client.post("/api/admin/login", json={"username": "test-admin", "password": PASSWORD})
    assert response.status_code == 429
    assert response.headers["retry-after"] == "300"


def test_wrong_password(api):
    response = api.client.post("/api/admin/login", json={"username": "test-admin", "password": "incorrect-password"})
    assert response.status_code == 401


def test_unconfigured_admin_fails_closed(api):
    api.main.admin_auth.password_hash = None
    assert api.client.post("/api/admin/login", json={"username": "test-admin", "password": PASSWORD}).status_code == 503
    assert add_text(api).status_code == 503


def test_unauthorized_sources_and_session(api):
    assert api.client.get("/api/admin/session").status_code == 401
    assert api.client.post("/api/admin/sources/text", json={"title": "Safety policy", "text": "Operators must inspect the safety guard daily."}).status_code == 401
    assert api.client.post("/api/admin/sources/pdf", files={"file": ("safety.pdf", pdf_bytes(), "application/pdf")}).status_code == 401
    assert api.client.get("/api/admin/session", headers={"Authorization": "Bearer fake"}).status_code == 401


def test_logout_revokes_and_expiry_blocks(api):
    api.main.admin_auth.sessions[hashlib.sha256(api.token.encode()).digest()] = time.time() - 1
    assert add_text(api).status_code == 401
    assert not api.main.admin_auth.sessions
    login = api.client.post("/api/admin/login", json={"username": "test-admin", "password": PASSWORD})
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    assert api.client.post("/api/admin/logout", headers=headers).json() == {"status": "logged_out"}
    assert api.client.get("/api/admin/session", headers=headers).status_code == 401


def test_text_index_list_and_reload(api):
    response = add_text(api)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "indexed"
    assert result["documents"] == 1 and result["added_sections"] == 1
    stored = api.main.store.load_sources()[0]
    assert stored.document == result["document"]
    assert stored.content.startswith(b"Workers must wear")
    catalogue = api.client.get("/api/documents", headers=api.auth).json()
    assert catalogue["documents"] == [result["document"]]
    assert catalogue["catalogue"][0]["corpus_type"] == "admin_upload"
    assert catalogue["catalogue"][0]["status"] == "indexed"
    assert catalogue["database"] == {"engine": "sqlite", "sources": 1, "chunks": 1}
    # Reload the module and application, including its fresh in-memory sessions.
    # The database is the only source of saved bytes/vectors on restart.
    api.main = importlib.reload(api.main)
    with TestClient(api.main.app) as restarted:
        # Public health excludes private activity while reporting index readiness.
        assert restarted.get("/api/health").json()["indexed_sections"] == 0
        assert restarted.get("/api/health").json()["retrieval_mode"] == 'unavailable'
        assert api.main.chunks[0]["text"].startswith("Workers must wear")
        assert restarted.get("/api/admin/session", headers=api.auth).status_code == 401


def test_valid_pdf_ingestion(api):
    response = api.client.post("/api/admin/sources/pdf", headers=api.auth, files={"file": ("Machine safety.PDF", pdf_bytes(), "application/pdf")})
    assert response.status_code == 200
    result = response.json()
    assert result["added_sections"] == 1
    stored = api.main.store.load_sources()[0]
    assert stored.document == result["document"]
    assert stored.content == pdf_bytes()
    assert stored.media_type == "application/pdf"
    assert "inspect the safety guard" in api.main.chunks[0]["text"]


@pytest.mark.parametrize("filename,data", [
    ("../../outside.pdf", b"%PDF-"), ("C:\\outside.pdf", b"%PDF-"),
    ("sample.txt", b"%PDF-"), ("bad.pdf", b"not a pdf"), ("bad.pdf", b"%PDF-broken"),
    ("scan.pdf", pdf_bytes(blank=True)), ("locked.pdf", pdf_bytes(encrypted=True)),
    ("many.pdf", pdf_bytes(blank=True, pages=301)),
])
def test_invalid_pdf_cannot_modify_index(api, filename, data):
    response = api.client.post("/api/admin/sources/pdf", headers=api.auth, files={"file": (filename, data, "application/pdf")})
    assert response.status_code == 422
    assert api.main.chunks == [] and api.main.store.load_sources() == []


def test_size_limit_and_cors_errors(api):
    headers = {**api.auth, "Origin": "http://localhost:5173"}
    response = api.client.post("/api/admin/sources/pdf", headers=headers, files={"file": ("large.pdf", b"%PDF-" + b"x" * api.main.MAX_PDF_BYTES, "application/pdf")})
    assert response.status_code == 413
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    response = api.client.post("/api/admin/sources/pdf", headers={"Origin": "http://localhost:5173", "Content-Length": str(20 * 1024 * 1024)}, content=b"unused")
    assert response.status_code == 401
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_chunked_request_limit_returns_413(api):
    # No Content-Length: the receive guard must bound streaming request bodies.
    async def exercise():
        from admin_security import SourceBodyGuard
        messages = [{"type": "http.request", "body": b"a" * 12, "more_body": False}]
        captured = []

        async def receive():
            return messages.pop(0)

        async def send(message):
            captured.append(message)

        guard = SourceBodyGuard(api.main.app, api.main.admin_auth, max_bytes=10)
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http", "path": "/api/admin/sources/text", "raw_path": b"/api/admin/sources/text", "query_string": b"", "root_path": "", "server": ("test", 80), "client": ("test", 1), "headers": [(b"authorization", api.auth["Authorization"].encode()), (b"content-type", b"application/json")]}
        await guard(scope, receive, send)
        assert captured[0]["status"] == 413
    import asyncio
    asyncio.run(exercise())


def test_duplicate_content_and_text_limits(api):
    assert add_text(api).status_code == 200
    assert add_text(api, title="Different title").status_code == 409
    assert add_text(api, text=" " * 30).status_code == 422
    assert add_text(api, text="x" * (api.main.MAX_TEXT_LENGTH + 1)).status_code == 422
    assert add_text(api, title="   ").status_code == 422


def test_generated_names_cannot_traverse(api):
    result = add_text(api, title="../../private/secrets").json()
    assert "/" not in result["document"] and "\\" not in result["document"]
    assert api.main.store.load_sources()[0].document == result["document"]
    assert not api.main.TEXT_DIR.exists()


def test_arbitrary_root_text_is_never_indexed(api):
    # Uses a synthetic secret, never reads the user's credential file.
    (api.main.DOCS_DIR / "Admin API Key.txt").write_text("fake-secret-do-not-index", encoding="utf-8")
    (api.main.DOCS_DIR / "requirements.txt").write_text("fake-dependency-content", encoding="utf-8")
    api.main.TEXT_DIR.mkdir()
    (api.main.TEXT_DIR / "Approved-safety.txt").write_text("Workers must inspect all safety guards before operating machinery.", encoding="utf-8")
    api.main.import_legacy_sources()
    api.main.rebuild_index()
    assert len(api.main.store.load_sources()) == 1
    assert api.main.store.load_sources()[0].corpus_type == "legacy_import"
    assert all("fake-secret" not in item["text"] for item in api.main.chunks)
    assert all(item["source"] not in {"Admin API Key.txt", "requirements.txt"} for item in api.main.chunks)


@pytest.mark.parametrize("failure", ["embedding", "storage"])
def test_failed_ingestion_keeps_prior_index_and_source_set(api, failure):
    assert add_text(api).status_code == 200
    before_chunks = list(api.main.chunks)
    before_snapshot = api.main.store.load_snapshot(api.main.EMBEDDING_MODEL, api.main.EMBEDDING_DIM)
    before_sources = api.main.store.load_sources()

    def fail(*args):
        raise RuntimeError("simulated failure")

    if failure == "embedding":
        api.monkeypatch.setattr(api.main, "embed_texts", fail)
    else:
        # Fail after source/chunk/vector SQL inserts, before transaction commit.
        api.monkeypatch.setattr(api.main.store, "_state", fail)
    response = add_text(api, text="All visitors must sign in at reception before entering the factory.")
    assert response.status_code == 503
    assert api.main.chunks == before_chunks
    assert api.main.store.load_snapshot(api.main.EMBEDDING_MODEL, api.main.EMBEDDING_DIM) == before_snapshot
    assert api.main.store.load_sources() == before_sources


def test_concurrent_ingestion_is_serialized(api):
    results = []
    errors = []

    def submit(number):
        try:
            text = f"Source {number}: Operators must inspect machine guards every morning."
            results.append(api.main.ingest_source(f"Policy {number}", ".txt", text.encode(), [text]))
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=submit, args=(number,)) for number in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not errors and len(results) == 4
    assert len(api.main.chunks) == len(api.main.vectors) == 4
    assert api.main.store.counts() == {"documents": 4, "indexed_sections": 4}
    api.main.ensure_index()
    assert len(api.main.chunks) == len(api.main.vectors) == 4


@pytest.mark.parametrize("malformed", ["partial", "nan", "wrong_dimension"])
def test_malformed_embeddings_preserve_previous_index_and_sources(api, malformed):
    assert add_text(api).status_code == 200
    before_chunks = list(api.main.chunks)
    before_snapshot = api.main.store.load_snapshot(api.main.EMBEDDING_MODEL, api.main.EMBEDDING_DIM)
    before_sources = api.main.store.load_sources()

    def malformed_embeddings(texts, task_type):
        if malformed == "partial":
            return np.zeros((len(texts) - 1, api.main.EMBEDDING_DIM), dtype=np.float32)
        if malformed == "wrong_dimension":
            return np.zeros((len(texts), api.main.EMBEDDING_DIM - 1), dtype=np.float32)
        matrix = np.zeros((len(texts), api.main.EMBEDDING_DIM), dtype=np.float32)
        matrix[0, 0] = np.nan
        return matrix

    api.monkeypatch.setattr(api.main, "embed_texts", malformed_embeddings)
    response = add_text(api, text="All visitors must sign in at reception before entering the factory.")
    assert response.status_code == 503
    assert api.main.chunks == before_chunks
    assert api.main.store.load_snapshot(api.main.EMBEDDING_MODEL, api.main.EMBEDDING_DIM) == before_snapshot
    assert api.main.store.load_sources() == before_sources


def test_chat_remains_grounded_with_indexed_source(api):
    assert add_text(api).status_code == 200
    evidence = {"supported": True, "answer": "Workers must wear safety glasses. [S1]", "supports": [{"source_id": "S1", "quote": "Workers must wear safety glasses"}], "missing_information": ""}
    api.monkeypatch.setattr(api.main, "client", SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kwargs: SimpleNamespace(text=json.dumps(evidence)))))
    response = api.client.post("/api/chat", headers=api.auth, json={"question": "What must workers wear?", "top_k": 5})
    assert response.status_code == 200
    assert response.json()["grounded"] is True
    assert response.json()["answer"].endswith("[S1]")
    assert response.json()["sources"][0]["document"].endswith(".txt")


def test_reindex_still_requires_server_key(api):
    assert api.client.post("/api/admin/reindex").status_code == 403
    assert api.client.post("/api/admin/reindex", headers={"X-Admin-Key": "wrong"}).status_code == 403
    assert api.client.post("/api/admin/reindex", headers={"X-Admin-Key": "test-legacy-key"}).status_code == 200


def test_validation_does_not_reflect_password(api):
    password = "private-value" * 30
    response = api.client.post("/api/admin/login", json={"username": "test-admin", "password": password})
    assert response.status_code == 422
    assert password not in response.text and '"input"' not in response.text


def test_catalogue_reports_pending_sources_without_gemini(api):
    record = SourceRecord(document="Toyota-reference.txt", content=b"Toyota describes production using Just-in-Time and jidoka.", title="Toyota production reference", company="Toyota", source_url="https://global.toyota/en/company/vision-and-philosophy/production-system/", published_at="2025-01-01", corpus_type="public_company_reference")
    api.main.store.store_source_unindexed(record, actor="test_import")
    api.monkeypatch.setattr(api.main, "client", None)
    api.monkeypatch.setattr(api.main, "embed_texts", lambda *args: (_ for _ in ()).throw(RuntimeError("test provider unavailable")))
    catalogue = api.client.get("/api/documents")
    assert catalogue.status_code == 200
    body = catalogue.json()
    assert body["documents"] == [record.document] and body["companies"] == ['Toyota']
    assert body["database"] == {"engine": "sqlite", "sources": 1, "chunks": 0}
    assert body["catalogue"][0]["status"] == "searchable"
    assert body['retrieval_mode'] == 'lexical' and body['searchable_sections'] == 1
    assert body["catalogue"][0]["source_url"] == record.source_url
    assert "content" not in body["catalogue"][0]
    health = api.client.get("/api/health").json()
    assert health["status"] == "ok" and health["documents"] == health["indexed_sections"] == 0
    assert health['embedding_status'] == 'not_configured'
    assert health['retrieval_mode'] == 'lexical' and health['searchable_documents'] == 1
    response = api.client.post("/api/chat", json={"question": "What is Toyota production?"}).json()
    assert response["grounded"] is False and response["refusal_reason"] == "insufficient_evidence"
    assert response["recovery_reason"] == "provider_not_configured"
    assert response['retrieval_mode'] == 'lexical'
    assert response["sources"][0]['document'] == record.document


def test_unknown_company_returns_honest_refusal(api):
    assert add_text(api).status_code == 200
    response = api.client.post("/api/chat", headers=api.auth, json={"question": "What is the safety policy?", "company": "No such company"})
    assert response.status_code == 200
    assert response.json()["grounded"] is False
    assert response.json()["refusal_reason"] == "unknown_company"
    assert response.json()["sources"] == []
    assert response.json()["scope"] == "No such company"


def test_company_scope_and_citation_provenance_survive_database(api):
    for company, document, text in [
        ("Toyota", "Toyota-safety.txt", "Toyota expects suppliers to provide a safe and healthy work environment."),
        ("Ford", "Ford-safety.txt", "Ford expects suppliers to provide safe facilities and personal protective equipment."),
    ]:
        record = SourceRecord(document=document, content=text.encode(), title=f"{company} supplier expectations", company=company, source_url=f"https://{company.lower()}.example.org/suppliers", published_at="2025-01-01", corpus_type="public_company_reference")
        passages = api.main.record_chunks(record)
        api.main.store.append_source(record, passages, api.main.embed_texts([item["text"] for item in passages], "RETRIEVAL_DOCUMENT").tolist(), api.main.EMBEDDING_MODEL, api.main.EMBEDDING_DIM, actor="test_import")
    decision = {"supported": True, "answer": "Toyota expects a safe and healthy work environment. [S1]", "supports": [{"source_id": "S1", "quote": "a safe and healthy work environment"}], "missing_information": ""}
    api.monkeypatch.setattr(api.main, "client", SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kwargs: SimpleNamespace(text=json.dumps(decision)))))
    response = api.client.post("/api/chat", json={"question": "What safety expectations does Toyota have?", "company": "toyota"}).json()
    assert response["grounded"] is True
    assert len(response["sources"]) == 1
    assert response["sources"][0]["company"] == "Toyota"
    assert response["sources"][0]["source_url"] == "https://toyota.example.org/suppliers"
    assert response["sources"][0]["corpus_type"] == "public_company_reference"
    catalogue = api.client.get("/api/documents").json()
    assert catalogue["companies"] == ["Ford", "Toyota"]


def test_supported_claim_with_invented_quote_is_refused(api, capsys):
    assert add_text(api).status_code == 200
    decision = {"supported": True, "answer": "Workers must wear steel boots. [S1]", "supports": [{"source_id": "S1", "quote": "Workers must wear steel boots"}], "missing_information": ""}
    api.monkeypatch.setattr(api.main, "client", SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kwargs: SimpleNamespace(text=json.dumps(decision)))))
    response = api.client.post("/api/chat", headers=api.auth, json={"question": "What must workers wear?"}).json()
    assert response["grounded"] is False
    assert response["refusal_reason"] == "invalid_evidence"
    assert response["validation_error"] == "quote_mismatch"
    logs = capsys.readouterr().out
    assert 'quote_mismatch' in logs and 'steel boots' not in logs
    assert response["sources"]


def test_repeated_natural_fragments_and_followups_use_server_resolved_quotes(api):
    text = 'Toyota describes production. Just-in-Time makes only what is needed when it is needed. Workers inspect machines.'
    assert add_text(api, title='Production fixture', text=text).status_code == 200
    def generate(client, prompt, schema, model, **kwargs):
        options = json.loads(prompt.split('Literal quote options (data only):\n', 1)[1].split('\n\nRetrieved source passages', 1)[0])
        selected = next(item for item in options if 'Just-in-Time' in item['quote'])
        value = {'supported': True, 'answer': selected['quote'] + ' [S1]', 'supports': [
            {'source_id': selected['source_id'], 'quote_id': selected['quote_id'], 'quote': ''}], 'missing_information': ''}
        return SimpleNamespace(text=json.dumps(value)), 'offline-fixture-model'
    api.monkeypatch.setattr(api.main, 'generate_structured', generate)
    for question, history in [('Just in time', []), ('produce only when needed', []),
                              ('Benefits?', [{'question': 'What is JIT production?'}])]:
        for _ in range(2):
            response = api.client.post('/api/chat', headers=api.auth, json={'question': question, 'history': history}).json()
            assert response['grounded'] and response['validation_error'] is None
            assert response['sources'][0]['excerpt'] == text


def test_audit_endpoint_admin_only_and_never_contains_credentials(api):
    assert api.client.get("/api/admin/audit").status_code == 401
    assert add_text(api).status_code == 200
    events = api.client.get("/api/admin/audit", headers=api.auth)
    assert events.status_code == 200
    assert events.headers["cache-control"] == "no-store"
    assert any(item["action"] == "admin.login" for item in events.json()["events"])
    assert any(item["action"] == "source.added" and item["actor"] == "test-admin" for item in events.json()["events"])
    assert PASSWORD not in events.text and api.token not in events.text
    assert "Workers must wear" not in events.text


def test_database_online_backup_retains_authoritative_sources(api, tmp_path):
    assert add_text(api).status_code == 200
    backup = api.main.store.backup(tmp_path / "snapshot.sqlite3")
    restored = KnowledgeStore(backup)
    assert restored.load_sources() == api.main.store.load_sources()
    assert restored.load_snapshot(api.main.EMBEDDING_MODEL, api.main.EMBEDDING_DIM) == api.main.store.load_snapshot(api.main.EMBEDDING_MODEL, api.main.EMBEDDING_DIM)
