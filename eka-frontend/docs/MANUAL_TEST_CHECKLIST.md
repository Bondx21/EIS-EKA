# Manual test checklist

## Department and Kaizen upgrade

- [ ] Visitors can see public references but no private document names, excerpts or company names.
- [ ] Employee sign-in grants only server-assigned private departments; administrator access can manage sources.
- [ ] Department cards show accessible source counts and open a question with the correct department selected.
- [ ] Company/department changes start separate conversations; follow-up questions send only bounded earlier questions.
- [ ] Private questions, answers, excerpts and Kaizen reports never enter browser storage.
- [ ] Logout/expiry/API or principal changes immediately clear private UI/history/metrics; delayed responses cannot restore them.
- [ ] Source company/department/audience classification is enforced by the server; choosing public explicitly publishes content.
- [ ] Kaizen separates local quotation evidence from externally supported research text and proposed outcomes.
- [ ] Missing comparable metrics stay unavailable; negative numeric values preserve their sign and zero baseline.
- [ ] Kaizen research failure/timeout does not produce invented scores or unsupported improvement claims.
- [ ] The `index_pending` service appears reachable; model/quota/provider errors show appropriate recovery guidance.
- [ ] Check all eight views, keyboard controls and mobile layouts against the real updated API after deployment.

Run against a local test backend or deployed service and record actual outcomes in VALIDATION.md. These are checks to perform, not claims of live completion.

## Admin access and source entry

- [ ] Before sign-in, Source Library offers admin sign-in; no enabled source form.
- [ ] Invalid admin ID/password gives an error and clears the password field.
- [ ] Valid sign-in displays the actual username/expiry and unlocks PDF/text entry.
- [ ] Browser localStorage/sessionStorage contains no password or admin token. Reload requires another sign-in.
- [ ] In Network tools, login uses JSON, uploads use Bearer Authorization and multipart field `file` with browser-generated boundary. No `/api/admin/reindex` request occurs.
- [ ] Valid PDF and titled text save/index through real API calls; catalogue/counts refresh after confirmed success.
- [ ] Test empty/scanned/encrypted/unreadable/oversized PDFs and short/oversized text. No false indexed status.
- [ ] Exact duplicate returns 409 and explains checking the catalogue.
- [ ] Revoke/expire the session on the server. A subsequent mutation fails 401 and locks UI access.
- [ ] Sign out and verify source entry locks immediately; successfully logged-out token fails when reused directly against FastAPI.
- [ ] Changing the configured API clears admin access and cannot forward an old token to the new API.
- [ ] A stalled upload/network loss leaves status unknown and suggests catalogue refresh; no automatic retry.
- [ ] Old backend 404/405 or unconfigured admin 503 reports deployment/configuration needed.
- [ ] Unauthenticated direct source POST is denied by the backend even if the UI is bypassed.
- [ ] After a backend restart, source data survives on persistent disk and prior admin tokens fail.

## Existing features

- [ ] Grey dark, Light and System appearances persist under `eka-theme`; system changes update live.
- [ ] Open all seven views at desktop/phone widths; keyboard focus and mobile drawer/Escape work; no horizontal overflow.
- [ ] Ask AI sends a real chat POST, shows actual grounding/refusal/sources and allows valid citations/copy/retry.
- [ ] Messages accept 1–2000 trimmed characters; blank input stays blocked. Enter sends and Shift+Enter adds a line; duplicate sends are blocked.
- [ ] Greetings and clarification replies render without evidence/refusal warnings; factual refusals and service failures retain guidance.
- [ ] Local history search/reopen/delete/confirmed clear and corrupted-storage handling work; history is browser-local.
- [ ] Catalogue/counts come from real API; unavailable/previous status remains explicit.
- [ ] Department scope and organization analytics limitations remain accurate.
- [ ] Settings tests a real health endpoint, identifies tested URL, rejects secret-bearing URLs and reports network/CORS/schema failures.

## Deployment

- [ ] Run typecheck, frontend tests/build, backend tests and proxy tests.
- [ ] Inspect archive/configuration: no `.env`, admin key, password/hash, test account, dependency cache or test source data included.
- [ ] Deploy backend with one process, admin hash and persistent documents/index directories; preserve original PDFs.
- [ ] Update proxy routes, Authorization preflights and multipart forwarding.
- [ ] Deploy dashboard and check the actual Wrangler URL/result.
- [ ] On the deployed site, exercise login, upload, catalogue, chat and logout against real services.
- [ ] Record deployment status truthfully; local tests/previews alone do not confirm live functionality.
