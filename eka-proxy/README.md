# EKA proxy with scoped knowledge and Kaizen routes

Optional replacement source for the existing `eis-knowledge-proxy` Worker. See `../ADMIN_SETUP.md` for the complete backend, credentials, storage and deployment setup.

Set `BACKEND_URL` in `wrangler.jsonc` to the real HTTPS backend origin and verify `ALLOWED_ORIGINS`. Deploying this folder replaces the named proxy Worker. Preserve the existing version and review any custom behavior in it before replacing it; that original source was not supplied.

The proxy allows health, document chat/catalogue, the department registry, reader access sessions, administrator source upload/metadata/audit, and the separate Kaizen analysis endpoint. The server-only legacy reindex route is excluded. It forwards caller Authorization and multipart/JSON bodies, strips cookies and admin keys, handles browser preflights, bounds request bodies, prevents backend redirects, and marks responses `no-store`. FastAPI enforces reader/administrator scope; the proxy never supplies a credential or grants department access.

Only `GET /api/documents` accepts a query: one syntactically bounded `department` identifier, which the backend validates against its registry and caller access. All other query strings, duplicate department parameters, token/key query parameters, unlisted routes, and wrong methods remain blocked. The Kaizen route forwards the question/company/department/history body to the backend; Google Search and measured-chart validation happen server-side, not in the Worker. `Retry-After` from rate limits is exposed to the browser.

```sh
node --test worker.test.mjs
npx wrangler login
npx wrangler deploy
```

The ten offline Node regression tests cover original forwarding/body/CORS protections plus reader sessions, department filtering, protected metadata updates, Kaizen context/error forwarding, and retry headers. No remote deployment was performed during this update. Publishing this Worker is necessary before a deployed dashboard can reach the added backend routes through its default API URL.
