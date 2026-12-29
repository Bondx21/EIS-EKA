# EKA — Enterprise Knowledge Assistant

EKA is a manufacturing knowledge workspace that combines document-backed question answering with source citations, access-controlled document libraries, and Kaizen research. The repository contains a React/TypeScript dashboard, a Python API, a Cloudflare proxy, and an attributed Toyota manufacturing reference pack.

## What it includes

- SQLite storage for source files, passages, provenance, vectors, and administrative audit events.
- Hybrid retrieval using BM25 terminology matching and Gemini semantic search.
- Evidence-first answers with citations and explicit handling of unsupported claims.
- Department-scoped private uploads and administrator/reader access controls.
- Kaizen analysis that separates local evidence, public research, and proposed improvements.
- A public dashboard at <https://eis-knowledge-dashboard.akhandbharat080.workers.dev/>.

## Run locally

Requires Python and a virtual environment. From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r eka-backend/requirements.txt
.\.venv\Scripts\python.exe run_local.py
```

Open <http://127.0.0.1:8000/>. Keyword retrieval and cited excerpts work with the supplied source pack. Gemini generation and full Kaizen research require a server-side `GEMINI_API_KEY`; see `eka-backend/.env.example`. Do not put secrets in frontend configuration or commit them.

For frontend development, use Node.js 22 or newer in `eka-frontend/`:

```sh
npm install
npm run dev
```

## Deployment and setup

See [REFINED_SETUP.md](REFINED_SETUP.md) for the full local and deployment procedure, and [ADMIN_SETUP.md](ADMIN_SETUP.md) for administrator configuration. Backend API details and privacy behavior are documented in [eka-backend/README.md](eka-backend/README.md) and [eka-frontend/docs/DEPARTMENTS_AND_KAIZEN.md](eka-frontend/docs/DEPARTMENTS_AND_KAIZEN.md).

## Repository layout

- `eka-backend/` — Python API, retrieval, database, and tests
- `eka-frontend/` — React and TypeScript dashboard
- `eka-proxy/` — Cloudflare Worker proxy
- `eka-company-sources/` — attributed public manufacturing references and source metadata
- `run_local.py` — local launcher
