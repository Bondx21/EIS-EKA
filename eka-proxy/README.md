# EKA proxy with admin routes

Optional replacement source for the existing `eis-knowledge-proxy` Worker. See `../ADMIN_SETUP.md` for the complete backend, credentials, storage and deployment setup.

Set `BACKEND_URL` in `wrangler.jsonc` to the real HTTPS backend origin and verify `ALLOWED_ORIGINS`. Deploying this folder replaces the named proxy Worker. Preserve the existing version and review any custom behavior in it before replacing it; that original source was not supplied.

The proxy allows only health, chat, catalogue, and the new admin routes; the server-only legacy reindex route is excluded. It forwards Authorization and multipart bodies, strips cookies and admin keys, handles browser preflights, bounds request bodies, prevents backend redirects, and marks responses `no-store`. FastAPI enforces authentication; the proxy never supplies an admin credential.

```sh
node --test worker.test.mjs
npx wrangler login
npx wrangler deploy
```

No remote deployment was performed during this update.
