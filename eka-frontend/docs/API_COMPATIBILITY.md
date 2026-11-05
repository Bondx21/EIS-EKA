# API compatibility

The department/Kaizen upgrade extends this baseline with employee sessions, private/public source metadata, department filtering and bounded previous-question context. See [DEPARTMENTS_AND_KAIZEN.md](DEPARTMENTS_AND_KAIZEN.md) for the current route additions and privacy policy. Public history still uses the original storage key; signed-in chats are now memory-only.

The original required health/chat response fields, API default and browser keys are preserved. The updated FastAPI backend adds admin authentication, SQLite storage, attributed public sources and catalogue reads. Retrieval now combines BM25/title terms with Gemini embeddings. Generation uses a structured evidence decision and validates citations plus exact quotations before returning a grounded answer.

| Request | Use |
| --- | --- |
| GET `/api/health` | Actual status/document/section/model values. |
| POST `/api/chat` | `{question,top_k,department,company?}`; actual `{answer,grounded,refusal_reason,sources,suggested_questions,scope}`. |
| GET `/api/documents` | Validated catalogue; older backend 404/405/501 remains an unavailable capability. |
| POST `/api/admin/login` | JSON `{username,password}`; returns `{access_token,token_type:'bearer',expires_at,username}`. |
| GET `/api/admin/session` | Bearer token; returns `{username,expires_at}`. |
| POST `/api/admin/logout` | Bearer token; revokes the session. |
| GET `/api/admin/audit` | Bearer token; operational records excluding secrets and source bodies. |
| POST `/api/admin/sources/pdf` | Bearer token, multipart field `file`; PDF up to 10 MiB. |
| POST `/api/admin/sources/text` | Bearer token, JSON `{title,text}`; title 3–120 chars, text 20–200,000 chars. |

Ingestion confirms `{status:'indexed',document,indexed_sections,documents,added_sections}`. Success requires a valid confirmed response. PDFs are bounded to 300 pages/250,000 extracted characters; blank/scanned/encrypted/unreadable inputs fail. Exact duplicates return 409. Source writes require server authentication, including requests sent outside the UI.

Chat accepts 1–2000 trimmed characters and uses `top_k:5`; blank messages are rejected locally. Department and company scope filter authorized sources before generation; unknown or unsupported scopes receive an honest refusal. Optional history contains at most six prior user messages, each bounded to 1,000 characters; assistant answers are excluded. Additive source fields include title, company, source_url, published_at, corpus_type, department_ids and visibility. Sources preserve positions even when malformed so citations cannot shift. Canonical in-range `[Sn]` links map to source position `n-1`. Grounding is the backend's reported evidence decision; it is not an independent frontend proof.

Optional `answer_method` distinguishes `conversation`, `clarification` and `source_excerpt`. Conversational replies omit evidence status and refusal guidance only when the backend explicitly returns `grounded:false`, `refusal_reason:null` and `sources:[]` without a service failure. Conflicting or incomplete metadata retains normal evidence guidance. Valid conversational and clarification replies are excluded from factual answer counts, grounding ratios and average factual answer times. Returned `model_used:null` remains null; the browser never invents an answer model.

API configuration accepts public HTTP(S) URLs without credentials, queries or fragments. Admin requests additionally require HTTPS except localhost development. Public requests omit cookies. Admin requests also omit cookies, add `Authorization: Bearer ...` after login, and use `cache:no-store`. PDF FormData sets its own multipart boundary. No browser request handles the existing `ADMIN_API_KEY` or calls `/api/admin/reindex`.

Admin ID/password hashes are configured on the server. The browser keeps the token only in mounted React state. Logout clears browser access immediately and requests server revocation; failures explicitly say revocation is unconfirmed. API changes, expiry and 401s clear access. Reload starts signed out. Sessions/rate limits are single-process server memory; restart revokes sessions.

Public requests have a 120-second fetch/body timeout. Admin ingestion allows 300 seconds. A timeout, network failure, invalid ingestion response or server failure may leave status unknown; refresh the catalogue before resubmitting. No upload is automatically retried. Backend validation messages are shown only for controlled 400/422 details; credentials/arbitrary errors are not logged or rendered.

The proxy must allow the new routes and Authorization preflights and preserve multipart bytes. The original live proxy source was unavailable; a tested replacement and deployment guide accompany this release. The earlier live backend lacks these capabilities until updated. See `../../REFINED_SETUP.md`. `/api/documents` now returns names plus catalogue, available companies and actual SQLite counts; pending sources are labelled and not included as indexed names.

Health counts are real non-negative integers, invalid schemas are errors, and stale/tested API readings remain labelled. A reachable `index_pending` service is distinct from offline. Public browser history retains actual chat fields and API provenance; authenticated chats and excerpts stay in memory only. Employee authentication and private department filtering are included in the upgrade; organization-wide analytics remains unavailable.
