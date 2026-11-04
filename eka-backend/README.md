# EKA backend — SQLite and manufacturing references

See `../REFINED_SETUP.md` for setup/deployment and `DATABASE.md` for schema/backup operations. The API stores authoritative source bytes, provenance, passages, normalized vectors and nonsecret operational audit records in SQLite using transactions. Run one Uvicorn worker on persistent storage.

Set `GEMINI_API_KEY`, admin ID/hash, `EIS_DATABASE_PATH`, and exact frontend CORS origins on the server. `setup_admin.py` generates the salted password hash. The companion Toyota manifest loads real public source bytes idempotently. `EKA_IMPORT_LEGACY=0` leaves previous dummy sources out; use1 to explicitly migrate PDFs/managed text. Existing source records are preserved.

PDF limits:10MiB,300pages,250,000 extracted characters. Public PDFs that normally open with an empty reader password are supported; files requiring a password are rejected. Scans require OCR. Text limit:20–200,000chars with title3–120chars. Admin-only ingestion is enforced before source-body parsing; exact duplicates reject409. Login is throttled; tokens are hashed in process memory and expire/revoke.

Chat adds optional `company` scope while retaining health/chat/source fields. Retrieval combines title-aware BM25 and Gemini embeddings. Structured generation returns an evidence decision, answer and exact supporting quotations; invalid citations or quotations cannot produce a grounded result. This reduces the usual generation flow to one request and preserves honest refusals. `/api/documents` returns backward-compatible names plus rich catalogue, companies and actual database counts. `/api/admin/audit` is protected and never returns passwords/tokens/source text.

The supplied database has four real source records and no synthetic vectors. A configured Gemini provider builds66 passages on startup; pending/unavailable indexing is reported truthfully. Model/dimension changes invalidate vector snapshots. The database is authoritative after migration; external PDF file edits do not change stored records automatically.

```text
python -m pip install -r requirements-dev.txt
python -m pytest tests -q
python evaluate_retrieval.py
```

Tests isolate temporary storage and provider fixtures. No live Gemini calls or deployment are implied by test passes. The packaged public-source evaluation has14 answerable and4 intentionally unanswerable questions.
