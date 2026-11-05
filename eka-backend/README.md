# EKA backend — SQLite and manufacturing references

Version 4 adds department scopes, assigned employee reader sessions, company/source metadata editing and bounded follow-up context. Public references remain accessible through the shared dashboard. New uploads default to **private** and are visible only to administrators or authenticated readers assigned to a matching department. Administrators may explicitly publish a source. All catalogue, chat, citation and company suggestion contexts are filtered on the server; changing a browser department does not grant access.

`POST /api/kaizen` accepts question/company/department/history and optional reader/admin Authorization. Company metadata and local passages are filtered with the same access rules before research. Unknown or inaccessible companies have the same refusal and disclose no private evidence. Research admits at most two concurrent analyses, three requests per authenticated account per five minutes and twenty globally per ten minutes. Anonymous traffic uses the global cap without placing all shared-proxy visitors in one restrictive IP bucket; 429 responses include Retry-After. Health counts reflect sources visible to the request's principal, while index readiness describes the real compatible global index.

The finite department registry is returned by `GET /api/departments`. Source `department_ids` can contain several registered IDs. `POST /api/admin/sources/metadata` edits title/company/department IDs/visibility without changing source bytes or fabricating embeddings. Text ingestion accepts these fields in JSON; PDF multipart accepts `company`, `title`, comma-separated `department_ids` and `visibility`. Administrator bearer tokens authorize both ingestion and reading. Employee bearer tokens authorize reading only.

Run `python setup_reader.py` locally for each real employee account you choose to configure. It prints a salted password-hash entry; add it to the server-only `READER_ACCOUNTS_JSON` array without removing other entries. `[]` disables employee login. No real employee accounts or passwords are supplied. Reader endpoints are `POST /api/access/login`, `GET /api/access/session`, and `POST /api/access/logout`; token/expiry rules match admin sessions and restart revokes sessions. Reader credentials are never stored in the source SQLite database or frontend assets.

`POST /api/chat` accepts optional Authorization, department registry ID, company, and `history:[{"question":"prior user question"}]` (at most 6 questions/6000 characters). Prior answers are rejected in history and cannot be source evidence. Fragments such as “JIT production” expand standard acronym terminology for retrieval. A follow-up uses prior questions to resolve its topic while every factual answer still requires source citations/quotes. Responses add `department_scope`, `model_used` and a safe optional `service_error` code. Quote membership verifies reference integrity; it is not a deterministic guarantee of semantic claim entailment.

The SQLite v1 → v2 migration assigns public starter references to useful departments and makes other existing sources private under General. It preserves source bytes/chunks/real vectors in a transaction. Administrators can then assign legacy/private sources to the appropriate departments. Back up the production database before deployment; do not overwrite it with the included public starter database.

Google's current model documentation lists `gemini-3.5-flash-lite` as stable with structured outputs: https://aistudio.google.com/docs/models/gemini-3.5-flash-lite . The default remains this model. `GEMINI_FALLBACK_MODEL=gemini-3.1-flash-lite` is tried once after model-not-found (404) or unavailable provider capacity (503); quota, permission, invalid-request failures and ambiguous timeouts never trigger model switching. Structured generation uses `response_json_schema`, no forced temperature, a 50-second per-call timeout and no SDK automatic retry, with at most two model attempts. Logs include operation/reason/HTTP code/actual model, never raw exceptions, credentials, questions or source text. A reachable API can report `index_pending`; changing its URL cannot fix a missing provider key/index.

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
