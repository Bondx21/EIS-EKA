# Durable EKA knowledge storage

`knowledge_store.py` stores complete source bytes, provenance, extracted chunks,
normalized embedding vectors and operational admin audit events in one SQLite
database. It uses WAL mode, foreign keys, parameterized SQL and full synchronous
transactions. No external database service or SQLite vector extension is required.

Schema version 2 adds source-level `department_ids` JSON and `visibility` (`public` or `private`). Opening a v1 database migrates these fields and assignments in a transaction without deleting source bytes, chunks, vectors or audit events. Existing public company references are classified to registry departments; existing uploads/legacy imports become private General sources until the administrator assigns their departments. Metadata updates retain the embedding revision and change authorization/lexical title context immediately. Employee credentials are server configuration, not source-database rows.

Set `EIS_DATABASE_PATH` to a location on the host's persistent disk, for example
`/var/data/eka/knowledge.sqlite3`. A database file on Render's ephemeral filesystem
can disappear after redeployment; adding SQLite alone does not make that storage
persistent. This release is intended for one backend instance. Multiple instances
need shared database/storage and distributed session/index coordination.

Source provenance includes title, company, official reference URL, publication
date, retrieval date, source SHA-256 and corpus classification. The classifications
are `public_company_reference`, `admin_upload`, and `legacy_import`. Public company
reference material is distinguishable from internal documents supplied by an
administrator. It must not be presented as a company's private policy database.

An indexed source is committed with its source bytes, chunks, vectors and audit
event in one transaction. Failed vector validation or any transaction error rolls
the entire transaction back. When the provider is unavailable, an upload can
commit its validated bytes and audit record together. Its passages become searchable
through BM25 and retain the source's visibility and department restrictions. A
successful vector build upgrades the catalogue status to `indexed`. A changed
embedding model or dimension invalidates the cached snapshot. The worker rebuilds
from the stored bytes and verifies source names and digests again before committing.
If an upload changes the source set during the build, the worker retries with the
updated source set. Original PDFs/owned text imports and the old index can be migrated
without making unrelated files in the backend folder eligible for retrieval.

Audit records contain time, actor, event code, outcome, document name and approved
counts/reason codes. They exclude passwords, tokens, source text and arbitrary
error bodies. Access to audit API endpoints must remain admin-protected.

## Inspect and back up

From the backend folder:

```sh
python manage_database.py --database /var/data/eka/knowledge.sqlite3 inspect
python manage_database.py --database /var/data/eka/knowledge.sqlite3 audit --limit 20
python manage_database.py --database /var/data/eka/knowledge.sqlite3 backup /var/data/eka/backups/knowledge-2026-11-04.sqlite3
```

The backup destination must be a new file; it never overwrites a backup or the
active database. SQLite's online backup API produces a coherent standalone file,
including current WAL changes. Copy the backup off the host and retain a recovery
copy before redeploying. Restore by stopping the backend, configuring a restored
copy as `EIS_DATABASE_PATH`, and restarting. Do not copy an actively changing main
database file by itself while omitting its WAL.

## Database API

- `store_source_unindexed(source, actor)` registers source bytes for lexical retrieval and marks the full-corpus vector snapshot pending.
- `append_source(source, chunks, vectors, model, dim, actor)`: atomic indexed source.
- `replace_snapshot(sources, chunks, vectors, model, dim, actor)`: atomic import/migration.
- `replace_index(chunks, vectors, model, dim, actor)`: re-embed existing stored sources.
- `load_sources()`: complete source records for rebuilding.
- `load_snapshot(model, dim)`: consistent chunks/float32 rows, or `None` for stale/invalid indexes.
- `catalogue()`, `counts()`: observed database metadata/counts.
- `audit_event(...)`, `recent_audit(limit)`: operational records without credential/body fields.
- `backup(destination)`: coherent standalone SQLite backup.

The module and its tests use Python's standard library. Run the independent storage
checks with:

```sh
python -m unittest discover -s tests -p test_knowledge_store.py -v
```
