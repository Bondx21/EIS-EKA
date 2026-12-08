# EKA — refined manufacturing knowledge workspace

Version 4 preserves the current animated dashboard and adds natural topic questions and follow-ups, department classification, server-enforced employee access, source metadata editing, and Kaizen research. The public dashboard uses its stable Cloudflare proxy automatically; visitors do not need to enter a Render URL. The existing share address is https://eis-knowledge-dashboard.akhandbharat080.workers.dev/ .

Public references remain open. New uploads default to private. Configure real employee IDs and password hashes with `eka-backend/setup_reader.py`, then set the resulting entries in Render's server-only `READER_ACCOUNTS_JSON`. Empty `[]` keeps employee sign-in disabled. Existing administrator access continues to manage all documents.

Kaizen derives company context from accessible local documents and performs bounded public research. It separates local evidence, web evidence, and proposed improvements. Numeric charts require comparable cited measurements; policy documents alone cannot establish business performance or a market rank. See `eka-backend/KAIZEN.md` and `eka-frontend/docs/DEPARTMENTS_AND_KAIZEN.md` for contracts, privacy and limits.

The default public research source is Wikipedia (`EKA_KAIZEN_RESEARCH_PROVIDER=wikimedia`), with actual article quotations, revision links and licenses. This avoids requiring Google Search allowance for the educational demo. Ordinary Gemini generation still uses the existing server key. An account with Search allowance can explicitly choose `google_search` later. Encyclopedia sources do not replace current company measurements or primary business reports.

This release uses the uppercase name **EKA — Enterprise Knowledge Assistant**, a custom SVG identity, a cleaner answer experience, a real SQLite database, and four attributed Toyota public manufacturing references.

## What changed

- Sources, original document bytes, provenance, passages, vectors and administrative audit events are stored transactionally in SQLite.
- Retrieval combines exact terminology (BM25) with Gemini semantic search and keeps company scope separate.
- Passages retain page and sentence/paragraph boundaries. Document titles participate in ranking, so cover pages do not dominate document-name questions.
- One structured Gemini generation request assesses evidence and writes the answer. A grounded result requires valid source references and exact quoted evidence from each cited passage. Unsupported or invalid evidence remains a refusal.
- Answer details retain the actual grounding/refusal result in an expandable section; the primary UI offers plain-language guidance.

## Real source material

The companion `eka-company-sources/` folder contains Toyota's Supplier Sustainability Guidelines (November 2021, 9 pages), Green Procurement Guidelines (January 2026, 24 pages), and clearly labelled short briefs of its official TPS and Health and Safety webpages. Manifest entries retain official URLs, checksums, versions and retrieval dates. These are public company references for an educational manufacturing workspace. Site-specific maintenance SOPs, PPE matrices, payroll and private company records still require your own approved documents.

The supplied `eka-backend/data/eka.sqlite3` contains the four real source records and original bytes. It contains **no fabricated embeddings**: indexing starts after the API is configured with your server-side Gemini key. The source pack imports idempotently into a new persistent database on startup, so committing a binary database to Git is unnecessary. An existing database is retained; importing sources never deletes its records.

## Local setup

From the extracted project root, install the backend dependencies and start the dashboard and API together:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r eka-backend/requirements.txt
.\.venv\Scripts\python.exe run_local.py
```

Open <http://127.0.0.1:8000/>. The launcher uses the supplied dashboard build and connects it to the same local backend. Use `--port 8786` if port 8000 is occupied. The ZIP keeps the frontend in `eka-animated-frontend/eka-frontend/`. The deployment repository keeps it in `eka-frontend/`. The launcher supports both layouts.

Keyword search and cited excerpts work with the supplied sources on first launch. Health reports `status=ok` when those sources are searchable. It reports vector counts and `embedding_status` separately. When Gemini is available, background indexing can add semantic retrieval and the service can generate document-based answers. During a provider outage, chat can quote a verified answer, show related passages, or explain a gap in the available documents. Kaizen retains cited local evidence and reports external research availability separately.

For local Gemini generation and full Kaizen research, copy `eka-backend/.env.example` to `eka-backend/.env` and set a working server-side `GEMINI_API_KEY`. To enable admin access, run `.\.venv\Scripts\python.exe eka-backend/setup_admin.py` and set the generated configuration in that file. Existing SQLite sources remain in place. Frontend development uses Node 22+ and `npm run dev` from the frontend directory. Its Settings screen accepts the local API URL for separate development servers.

## Render and Cloudflare deployment

1. Put the `eka-backend/`, `eka-company-sources/`, and `eka-frontend/` folders at the repository root linked to Render. **Leave Render Root Directory blank**. Render excludes files outside a selected root directory, so choosing `eka-backend` would hide the source pack. See [Render monorepo documentation](https://render.com/docs/monorepo-support).
2. Build: `pip install -r eka-backend/requirements.txt`.
3. Start: `uvicorn main:app --app-dir eka-backend --host 0.0.0.0 --port $PORT --workers 1`. Set the health-check path to `/api/health`.
4. Attach a persistent disk at `/var/data/eka` and configure:

```text
GEMINI_API_KEY=your existing server key
ADMIN_USERNAME=your chosen ID
ADMIN_PASSWORD_HASH=generated by setup_admin.py
ADMIN_SESSION_SECONDS=3600
EIS_DATABASE_PATH=/var/data/eka/eka.sqlite3
EKA_LOAD_STARTER=1
EKA_STARTER_MANIFEST=eka-company-sources/manifest.json
EKA_IMPORT_LEGACY=0
CORS_ORIGINS=https://eis-knowledge-dashboard.akhandbharat080.workers.dev
```

Use one backend process/instance. [Persistent disks require a paid Render service](https://render.com/docs/disks); ephemeral hosting can lose uploads. The disk is available at runtime, so let application startup import the sources and build embeddings instead of seeding it during the build. Sessions/throttling stay in process memory and restart signs administrators out. Back up through `manage_database.py`, which uses SQLite's coherent online backup. The manifest path above is relative to the repository root; the local backend-folder setup uses `../eka-company-sources/manifest.json`.

5. In `eka-proxy/`, set `BACKEND_URL` in its Worker configuration to the actual Render HTTPS origin. Review the replacement proxy against your existing code/version; it forwards JSON, multipart and Authorization for the new routes, including protected audit reads. Run `npx wrangler login` then `npx wrangler deploy`.
6. In `eka-frontend/`, the supplied `dist/` is already built. Run `npx wrangler deploy --assets ./dist` using the account that owns your Worker subdomain. Rebuild only after changing frontend source/build settings.
7. Test Settings, the real catalogue, Toyota question suggestions, admin sign-in/upload and logout. Deploying only the dashboard leaves the new backend capabilities unavailable.

Validate the actual shared link after deployment. Offline tests and browser fixtures establish contracts and access behavior; they do not establish live Gemini generation, Search availability or real-world recommendation accuracy.

## Database and evaluation commands

From the backend:

```text
python manage_database.py inspect
python manage_database.py backup /path/to/new-backup.sqlite3
python seed_database.py --database /path/to/new.sqlite3
python evaluate_retrieval.py --output retrieval-report.json
```

Do not replace a production database with the starter database after accepting uploads. Keep private source databases/backups out of Git and frontend assets. The supplied starter database contains only the documented public source pack.

The retrieval benchmark covers14 answerable questions plus4 unanswerable scope/inference cases. Expected pages and all required evidence terms are present in the top5 lexical results for14/14 answerable cases. This measures source retrieval, not Gemini answer accuracy. Querying a different company, an absent internal procedure, or an unsupported fact should still be refused.
