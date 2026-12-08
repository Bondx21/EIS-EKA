"""Durable, transactional EKA source and vector storage using standard-library SQLite.

Source bytes are authoritative. Embeddings are derived and only returned for the
exact model/dimension revision used to build them. No passwords or bearer tokens
belong in this database. A hosted deployment must put this file on persistent disk.
"""
from __future__ import annotations

from array import array
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import sys
import threading
from typing import Iterable, Mapping
from urllib.parse import urlparse
from departments import normalize_departments, classify_public_source


class DuplicateSourceError(ValueError):
    """A document name or byte-identical source already exists."""


class IndexConfigurationError(ValueError):
    """A rebuild is required before appending an incompatible vector revision."""


@dataclass(frozen=True)
class SourceRecord:
    document: str
    content: bytes
    media_type: str = "text/plain"
    title: str | None = None
    company: str | None = None
    source_url: str | None = None
    published_at: str | None = None
    corpus_type: str = "admin_upload"
    retrieved_at: str | None = None
    department_ids: tuple[str, ...] | None = None
    visibility: str | None = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(value: str | None, maximum: int, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or "\x00" in value:
        raise ValueError(f"Invalid {field}")
    return value.strip()


def _source(source: SourceRecord | Mapping) -> SourceRecord:
    if isinstance(source, Mapping):
        source = SourceRecord(**source)
    if not isinstance(source, SourceRecord):
        raise ValueError("Expected a SourceRecord")
    document = _text(source.document, 255, "document name")
    if document is None:
        raise ValueError("Document name is required")
    if any(char in document for char in ("/", "\\")) or any(ord(char) < 32 for char in document):
        raise ValueError("Document names must not contain paths or control characters")
    if not isinstance(source.content, bytes) or not source.content:
        raise ValueError("Sources must contain non-empty bytes")
    media_type = _text(source.media_type, 120, "media type")
    if source.corpus_type not in {"admin_upload", "public_company_reference", "legacy_import"}:
        raise ValueError("Unknown source corpus type")
    visibility = source.visibility or ('public' if source.corpus_type == 'public_company_reference' else 'private')
    if visibility not in {'public', 'private'}:
        raise ValueError('Source visibility must be public or private')
    department_ids = normalize_departments(source.department_ids if source.department_ids is not None else (
        classify_public_source(document, source.title) if source.corpus_type == 'public_company_reference' else None))
    source_url = _text(source.source_url, 2000, "source URL")
    if source_url:
        parsed = urlparse(source_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Source URL must be a public HTTP(S) address without credentials")
    return SourceRecord(
        document=document, content=source.content, media_type=media_type,
        title=_text(source.title, 500, "source title") or document,
        company=_text(source.company, 200, "company"), source_url=source_url,
        published_at=_text(source.published_at, 80, "publication date"),
        corpus_type=source.corpus_type,
        retrieved_at=_text(source.retrieved_at, 80, "retrieval date"),
        department_ids=department_ids, visibility=visibility,
    )


def _vectors(rows: Iterable, dimension: int) -> list[bytes]:
    if not isinstance(dimension, int) or isinstance(dimension, bool) or not 1 <= dimension <= 4096:
        raise ValueError("Invalid embedding dimension")
    result = []
    for row in rows:
        values = [float(value) for value in row]
        if len(values) != dimension or not all(math.isfinite(value) for value in values):
            raise ValueError("Embedding dimensions and values must be valid")
        norm = math.sqrt(math.fsum(value * value for value in values))
        if not math.isfinite(norm) or norm <= 1e-12:
            raise ValueError("Embedding vectors must have a nonzero finite norm")
        packed = array("f", (value / norm for value in values))
        if sys.byteorder != "little":
            packed.byteswap()
        result.append(packed.tobytes())
    return result


def _decode(blob: bytes, dimension: int) -> list[float]:
    if len(blob) != dimension * 4:
        raise ValueError("Stored embedding byte count is invalid")
    row = array("f")
    row.frombytes(blob)
    if sys.byteorder != "little":
        row.byteswap()
    if not all(math.isfinite(value) for value in row):
        raise ValueError("Stored embedding values are invalid")
    norm = math.sqrt(math.fsum(value * value for value in row))
    if abs(norm - 1.0) > 1e-3:
        raise ValueError("Stored embeddings must be normalized")
    return row.tolist()


class KnowledgeStore:
    """Each call uses its own SQLite connection; writes are one atomic transaction."""

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with self._connection() as connection:
            schema_version = connection.execute("PRAGMA user_version").fetchone()[0]
            if schema_version not in {0, 1, 2}:
                raise ValueError("This database schema requires a newer EKA version")
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS sources (
                    id INTEGER PRIMARY KEY,
                    document TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    company TEXT,
                    source_url TEXT,
                    published_at TEXT,
                    retrieved_at TEXT,
                    corpus_type TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    sha256 TEXT NOT NULL UNIQUE,
                    content BLOB NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY,
                    source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL,
                    page INTEGER NOT NULL,
                    section TEXT NOT NULL,
                    version TEXT NOT NULL,
                    department TEXT NOT NULL,
                    text TEXT NOT NULL,
                    UNIQUE(source_id, position)
                );
                CREATE TABLE IF NOT EXISTS vectors (
                    chunk_id INTEGER PRIMARY KEY REFERENCES chunks(id) ON DELETE CASCADE,
                    model TEXT NOT NULL,
                    dimensions INTEGER NOT NULL,
                    embedding BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS index_state (
                    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
                    model TEXT NOT NULL,
                    dimensions INTEGER NOT NULL,
                    built_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    actor TEXT,
                    action TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    document TEXT,
                    details TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS chunks_source ON chunks(source_id);
                CREATE INDEX IF NOT EXISTS sources_company ON sources(company);
            """)
            # ALTER and all v1 metadata assignments commit together. Source bytes,
            # chunks and real vectors are preserved; metadata does not re-embed text.
            connection.execute('BEGIN IMMEDIATE')
            try:
                columns = {row['name'] for row in connection.execute('PRAGMA table_info(sources)')}
                if 'department_ids' not in columns:
                    connection.execute("ALTER TABLE sources ADD COLUMN department_ids TEXT NOT NULL DEFAULT '[\"general\"]'")
                if 'visibility' not in columns:
                    connection.execute("ALTER TABLE sources ADD COLUMN visibility TEXT NOT NULL DEFAULT 'private'")
                if schema_version < 2:
                    for row in connection.execute('SELECT id,document,title,corpus_type FROM sources').fetchall():
                        public = row['corpus_type'] == 'public_company_reference'
                        ids = classify_public_source(row['document'], row['title']) if public else ('general',)
                        connection.execute('UPDATE sources SET department_ids=?,visibility=? WHERE id=?',
                                           (json.dumps(sorted(ids)), 'public' if public else 'private', row['id']))
                connection.execute('PRAGMA user_version=2')
                connection.execute('COMMIT')
            except BaseException:
                connection.execute('ROLLBACK')
                raise

    @contextmanager
    def _connection(self):
        connection = sqlite3.connect(str(self.path), timeout=15, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=15000")
        connection.execute("PRAGMA synchronous=FULL")
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def _transaction(self):
        with self.lock, self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.execute("COMMIT")
            except BaseException:
                connection.execute("ROLLBACK")
                raise

    @staticmethod
    def _insert_source(connection, source: SourceRecord):
        try:
            cursor = connection.execute(
                """INSERT INTO sources(document,title,company,source_url,published_at,retrieved_at,
                   corpus_type,media_type,sha256,content,created_at,department_ids,visibility) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (source.document, source.title, source.company, source.source_url, source.published_at,
                 source.retrieved_at, source.corpus_type, source.media_type,
                  hashlib.sha256(source.content).hexdigest(), sqlite3.Binary(source.content), _now(), json.dumps(source.department_ids), source.visibility),
            )
        except sqlite3.IntegrityError as exc:
            raise DuplicateSourceError("This source name or byte-identical content already exists") from exc
        return cursor.lastrowid

    @staticmethod
    def _insert_chunks(connection, chunks, packed_vectors, model, dimension):
        if len(chunks) != len(packed_vectors):
            raise ValueError("Chunk and embedding counts must match")
        sources = {row["document"]: row["id"] for row in connection.execute("SELECT id,document FROM sources")}
        positions = {row["source_id"]: row["count"] for row in connection.execute("SELECT source_id,COUNT(*) AS count FROM chunks GROUP BY source_id")}
        for item, vector in zip(chunks, packed_vectors):
            source_id = sources.get(item.get("source"))
            if source_id is None:
                raise ValueError("Every chunk must reference a stored source")
            text = _text(item.get("text"), 1_000_000, "chunk text")
            if text is None:
                raise ValueError("Chunks must contain text")
            page = item.get("page", 1)
            if not isinstance(page, int) or isinstance(page, bool) or page < 1:
                raise ValueError("Chunk pages must be positive integers")
            position = positions.get(source_id, 0)
            positions[source_id] = position + 1
            cursor = connection.execute(
                "INSERT INTO chunks(source_id,position,page,section,version,department,text) VALUES (?,?,?,?,?,?,?)",
                (source_id, position, page, _text(item.get("section"), 500, "section") or f"Page {page}",
                 _text(item.get("version"), 500, "version") or "Unspecified in source document",
                 _text(item.get("department"), 200, "department") or "general", text),
            )
            connection.execute("INSERT INTO vectors(chunk_id,model,dimensions,embedding) VALUES (?,?,?,?)",
                               (cursor.lastrowid, model, dimension, sqlite3.Binary(vector)))

    @staticmethod
    def _state(connection, model, dimension):
        connection.execute("INSERT INTO index_state(singleton,model,dimensions,built_at) VALUES (1,?,?,?) ON CONFLICT(singleton) DO UPDATE SET model=excluded.model,dimensions=excluded.dimensions,built_at=excluded.built_at",
                           (model, dimension, _now()))

    @staticmethod
    def _audit(connection, action, actor, outcome, document=None, details=None):
        if not isinstance(action, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}", action):
            raise ValueError("Audit actions must be short event codes")
        if outcome not in {"success", "failure", "denied"}:
            raise ValueError("Unknown audit outcome")
        actor = _text(actor, 128, "audit actor")
        document = _text(document, 255, "audit document")
        safe = dict(details or {})
        if set(safe) - {"reason_code", "sections", "documents", "source_count", "embedding_model", "embedding_dim"}:
            raise ValueError("Audit details may only contain approved operational fields")
        if "reason_code" in safe and not re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", str(safe["reason_code"])):
            raise ValueError("Audit reason must be a code, never an error body")
        for key in ("sections", "documents", "source_count", "embedding_dim"):
            if key in safe and (not isinstance(safe[key], int) or isinstance(safe[key], bool) or safe[key] < 0):
                raise ValueError("Audit counts must be non-negative integers")
        if "embedding_model" in safe:
            safe["embedding_model"] = _text(safe["embedding_model"], 200, "embedding model")
        connection.execute("INSERT INTO audit_events(created_at,actor,action,outcome,document,details) VALUES (?,?,?,?,?,?)",
                           (_now(), actor, action, outcome, document, json.dumps(safe, ensure_ascii=False)))

    def append_source(self, source, chunks, vectors, model: str, dim: int, actor: str | None = None):
        source = _source(source)
        model = _text(model, 200, "embedding model")
        if model is None:
            raise ValueError("Embedding model is required")
        chunks = list(chunks)
        if not chunks or any(item.get("source") != source.document for item in chunks):
            raise ValueError("Submitted chunks must belong to this source")
        packed = _vectors(vectors, dim)
        with self._transaction() as connection:
            state = connection.execute("SELECT model,dimensions FROM index_state WHERE singleton=1").fetchone()
            existing = connection.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            source_count = connection.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
            if (source_count and state is None) or (existing and (state["model"] != model or state["dimensions"] != dim)):
                raise IndexConfigurationError("Rebuild the stored source index before changing embedding configuration")
            self._insert_source(connection, source)
            self._insert_chunks(connection, chunks, packed, model, dim)
            self._state(connection, model, dim)
            self._audit(connection, "source.added", actor, "success", source.document, {"sections": len(chunks)})
            return self._counts(connection)

    def store_source_unindexed(self, source, actor: str | None = None):
        """Commit searchable source bytes and invalidate the full-corpus vector snapshot."""
        source = _source(source)
        with self._transaction() as connection:
            self._insert_source(connection, source)
            connection.execute("DELETE FROM index_state")
            self._audit(connection, "source.registered", actor, "success", source.document)
            return {**self._counts(connection), "status": "pending"}

    def replace_snapshot(self, sources, chunks, vectors, model: str, dim: int, actor: str | None = None):
        """Atomic migration/import. All source bytes and their index move together."""
        sources = [_source(source) for source in sources]
        chunks = list(chunks)
        model = _text(model, 200, "embedding model")
        if model is None:
            raise ValueError("Embedding model is required")
        packed = _vectors(vectors, dim)
        with self._transaction() as connection:
            connection.execute("DELETE FROM sources")
            for source in sources:
                self._insert_source(connection, source)
            self._insert_chunks(connection, chunks, packed, model, dim)
            self._state(connection, model, dim)
            self._audit(connection, "index.replaced", actor, "success", details={"source_count": len(sources), "sections": len(chunks)})
            return self._counts(connection)

    def replace_index(self, chunks, vectors, model: str, dim: int, actor: str | None = None, *, expected_sources=None):
        """Re-embed the authoritative stored sources without changing their bytes."""
        chunks = list(chunks)
        model = _text(model, 200, "embedding model")
        if model is None:
            raise ValueError("Embedding model is required")
        packed = _vectors(vectors, dim)
        with self._transaction() as connection:
            if expected_sources is not None:
                current = {row['document']: row['sha256'] for row in connection.execute('SELECT document,sha256 FROM sources')}
                if current != expected_sources:
                    raise IndexConfigurationError("Sources changed during embedding. Retry using the current source set.")
            connection.execute("DELETE FROM chunks")
            self._insert_chunks(connection, chunks, packed, model, dim)
            self._state(connection, model, dim)
            self._audit(connection, "index.rebuilt", actor, "success", details={"sections": len(chunks), "embedding_model": model, "embedding_dim": dim})
            return self._counts(connection)

    def load_sources(self) -> list[SourceRecord]:
        with self._connection() as connection:
            return [SourceRecord(document=row["document"], content=bytes(row["content"]), media_type=row["media_type"], title=row["title"], company=row["company"], source_url=row["source_url"], published_at=row["published_at"], retrieved_at=row["retrieved_at"], corpus_type=row["corpus_type"], department_ids=normalize_departments(json.loads(row['department_ids'])), visibility=row['visibility'])
                    for row in connection.execute("SELECT * FROM sources ORDER BY id")]

    def load_snapshot(self, model: str, dim: int):
        """Return (chunks, float32 rows), or None when absent/stale/corrupt."""
        with self._connection() as connection:
            connection.execute("BEGIN")
            try:
                state = connection.execute("SELECT model,dimensions FROM index_state WHERE singleton=1").fetchone()
                if state is None or state["model"] != model or state["dimensions"] != dim:
                    return None
                if connection.execute("SELECT 1 FROM sources s WHERE NOT EXISTS (SELECT 1 FROM chunks c WHERE c.source_id=s.id) LIMIT 1").fetchone():
                    return None
                rows = connection.execute("""SELECT c.*,s.document,s.title,s.company,s.source_url,s.published_at,s.retrieved_at,s.corpus_type,s.department_ids,s.visibility,
                    v.model,v.dimensions,v.embedding FROM chunks c JOIN sources s ON s.id=c.source_id
                    LEFT JOIN vectors v ON v.chunk_id=c.id ORDER BY c.id""").fetchall()
                chunks, vectors = [], []
                for row in rows:
                    if row["model"] != model or row["dimensions"] != dim or row["embedding"] is None:
                        return None
                    try:
                        vector = _decode(row["embedding"], dim)
                    except (TypeError, ValueError):
                        return None
                    vectors.append(vector)
                    chunks.append({"text": row["text"], "source": row["document"], "page": row["page"], "section": row["section"], "version": row["version"], "department": row["department"], "title": row["title"], "company": row["company"], "source_url": row["source_url"], "published_at": row["published_at"], "retrieved_at": row["retrieved_at"], "corpus_type": row["corpus_type"], 'department_ids': list(normalize_departments(json.loads(row['department_ids']))), 'visibility': row['visibility']})
                return chunks, vectors
            finally:
                connection.execute("ROLLBACK")

    @staticmethod
    def _counts(connection):
        return {"documents": connection.execute("SELECT COUNT(*) FROM sources").fetchone()[0],
                "indexed_sections": connection.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]}

    def counts(self):
        with self._connection() as connection:
            return self._counts(connection)

    def catalogue(self):
        with self._connection() as connection:
            indexed = connection.execute("SELECT 1 FROM index_state WHERE singleton=1").fetchone() is not None
            rows = connection.execute("""SELECT s.document,s.title,s.company,s.source_url,s.published_at,s.retrieved_at,s.corpus_type,
                s.media_type,s.sha256,s.created_at,s.department_ids,s.visibility,length(s.content) AS bytes,COUNT(c.id) AS sections
                FROM sources s LEFT JOIN chunks c ON c.source_id=s.id GROUP BY s.id ORDER BY s.title COLLATE NOCASE""")
            result = []
            for row in rows:
                item = dict(row)
                item['department_ids'] = list(normalize_departments(json.loads(item['department_ids'])))
                item["status"] = "indexed" if indexed and item["sections"] > 0 else "pending"
                result.append(item)
            return result

    def update_metadata(self, document, changes, actor=None):
        allowed = {'title', 'company', 'department_ids', 'visibility'}
        if not isinstance(changes, dict) or not changes or set(changes) - allowed:
            raise ValueError('Supply editable source metadata')
        values = {}
        if 'title' in changes:
            values['title'] = _text(changes['title'], 120, 'source title')
            if values['title'] is None:
                raise ValueError('Source title is required')
        if 'company' in changes:
            values['company'] = _text(changes['company'], 200, 'company')
        if 'department_ids' in changes:
            values['department_ids'] = json.dumps(normalize_departments(changes['department_ids']))
        if 'visibility' in changes:
            if changes['visibility'] not in {'public', 'private'}:
                raise ValueError('Source visibility must be public or private')
            values['visibility'] = changes['visibility']
        with self._transaction() as connection:
            if not connection.execute('SELECT 1 FROM sources WHERE document=?', (document,)).fetchone():
                raise KeyError('Source not found')
            assignments = ','.join(key + '=?' for key in values)
            connection.execute('UPDATE sources SET ' + assignments + ' WHERE document=?', (*values.values(), document))
            self._audit(connection, 'source.metadata_updated', actor, 'success', document)
        return next(item for item in self.catalogue() if item['document'] == document)

    def audit_event(self, action: str, actor: str | None, outcome: str, document=None, details=None):
        with self._transaction() as connection:
            self._audit(connection, action, actor, outcome, document, details)

    def recent_audit(self, limit: int = 50):
        limit = max(1, min(int(limit), 200))
        with self._connection() as connection:
            result = []
            for row in connection.execute("SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (limit,)):
                item = dict(row)
                item["details"] = json.loads(item["details"])
                result.append(item)
            return result

    def backup(self, destination: str | Path):
        """SQLite online backup includes WAL changes in a coherent standalone file."""
        destination = Path(destination).expanduser().resolve()
        if destination == self.path or destination.exists():
            raise ValueError("Choose a new backup file path distinct from the database")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with self.lock, self._connection() as source:
            target = sqlite3.connect(str(destination))
            try:
                source.backup(target)
            finally:
                target.close()
        return destination
