# EKA — Enterprise Knowledge Assistant

React + TypeScript + Vite dashboard for the EIS Gemini RAG API, retaining the deployed animated grey layout, light/system appearance, real API answers, citations and eight views.

The department and Kaizen upgrade adds server-authorized private employee access, company/department source classification, contextual questions and evidence-based improvement comparisons. Read [DEPARTMENTS_AND_KAIZEN.md](docs/DEPARTMENTS_AND_KAIZEN.md) for access, privacy, API and comparative-data behavior.

This release adds **a custom EKA identity, real Toyota public references, SQLite storage and improved retrieval/answer presentation** alongside admin-only PDF/text entry. Deploy the accompanying `../eka-backend/` and configure its admin account and Gemini key. The supplied original backend files remain preserved; this updated copy uses scoped hybrid retrieval and structured evidence-first generation.

## Run and build

Use Node 22 LTS or newer:

```sh
npm install
npm run dev
npm run typecheck
npm test
npm run build
npm run preview
```

A pnpm lockfile is included; `pnpm install --frozen-lockfile` is an alternative. `dist/` contains the built site. See [VALIDATION.md](docs/VALIDATION.md) for actual verification.

The default public API is `https://eis-knowledge-proxy.akhandbharat080.workers.dev`. Set a public `VITE_API_BASE_URL` in `.env.local` or choose an API in Settings. The browser-local `eka-api-url` override takes precedence. Public configuration must contain no password, admin hash, API key or token.

## Admin setup and deployment

Follow [the full refined setup guide](../REFINED_SETUP.md) for the real source pack, SQLite database, account creation, persistent storage, proxy routes and deployment order. Run `python setup_admin.py` in the backend to choose your admin ID/password and generate the server-only password hash. There is no default password.

Open Access Control to sign in, then Source Library to upload a PDF or paste text. Tokens are kept only in React memory; logout, expiry, reload or a changed API clears admin access. Every source write requires backend authentication. Public chat/catalogue reads remain available.

The existing live proxy/backend may still report admin features unavailable until updated. The frontend never calls the legacy `/api/admin/reindex` or handles `X-Admin-Key`.

## Cloudflare dashboard deploy

From this folder:

```sh
npx wrangler login
npm run build
npx wrangler deploy --assets ./dist
```

The configured Worker name is `eis-knowledge-dashboard`. Verify Wrangler's actual result/URL. Allow the dashboard origin in proxy/backend CORS, including `Authorization` preflights for admin requests. No remote deployment was performed while preparing this update.

## Views and storage

- Ask AI: real chat, actual grounding/refusal, valid citation navigation, retry/copy/feedback.
- Source Library: actual health counts/catalogue; admin PDF upload or text entry; browser-observed source trail.
- Department Knowledge: real department registry, accessible source counts and a shortcut to department-scoped questions.
- Kaizen: documented local baseline, externally researched comparators/case studies, proposed improvements and cited comparisons; numeric gaps remain unavailable.
- Answer History: search/reopen/delete/confirmed clear of browser-local conversations.
- Access Control: server-configured employee department permissions and administrator source management, with sign-in, session check and logout.
- Admin Analytics: live health and browser-local measurements; organization metrics remain unavailable.
- Settings: public API configuration and real connection tests.

`eka-history-v1`, `eka-api-url` and `eka-theme` are browser-local. Public chats persist there. Signed-in conversations and evidence stay only in memory and clear when access changes; passwords and administrator/employee tokens are not stored in localStorage or sessionStorage. Sources and derived vectors are stored transactionally in the backend SQLite database; use a persistent database path for lasting uploads. Toyota reference sources are labelled public material with dates and original URLs; internal operating procedures need your own approved documents and explicit company/department/audience classification.

Chat requests allow 120 seconds; source ingestion allows five minutes and shows an unknown-result warning after a lost response/timeout. Check the catalogue before retrying. No remote source URL fetching or OCR is included. See [API_COMPATIBILITY.md](docs/API_COMPATIBILITY.md), [FEATURE_MATRIX.md](docs/FEATURE_MATRIX.md), and [MANUAL_TEST_CHECKLIST.md](docs/MANUAL_TEST_CHECKLIST.md).
