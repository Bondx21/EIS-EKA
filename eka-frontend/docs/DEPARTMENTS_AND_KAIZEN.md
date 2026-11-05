# Department access and continuous improvement

The upgrade preserves the deployed animated EKA layout and adds Kaizen beside Chat and Sources. Department Knowledge now displays the service's registry and the sources available to the current visitor, employee or administrator.

## Access and retention

Public reference sources remain available without sign-in. Employee reader accounts can read private material only in their server-assigned departments. Existing administrators can read and manage all sources. Reader and administrator sessions are separate; administrator access takes precedence while signed in.

Passwords and tokens are never written to localStorage or sessionStorage. Public chats keep the existing browser history. Every signed-in chat is memory-only and is cleared on logout, expiry, API change or principal change. Private history, source excerpts, analytics and Kaizen reports are hidden immediately when access changes; delayed responses cannot restore a previous principal's content. Reload starts signed out.

Configure actual employee IDs, password hashes and department memberships on the server. There are no invented/default employee accounts. If employee sign-in is disabled, the UI reports configuration is required rather than offering a fake login.

## Sources and conversation

Source entry lets administrators select company, one or more departments and audience. New uploads default to private. Choosing "Everyone, including visitors" explicitly publishes the content. Source Library also offers an editor for the title/company/department/audience of existing documents.

Chat sends company and department selectors plus up to six preceding questions, at most 1,000 characters each. Previous answer text is not sent as context. Changing API/company/department/access starts a separate conversation. The server applies source authorization before retrieval; UI selectors are not security controls.

The API's `index_pending` status means the service is reachable but retrieval indexing is not ready. It does not display as offline. Model-unavailable, quota, provider-access and request-configuration failures have specific guidance distinct from insufficient company evidence. The actual response model is available under Answer details.

## Kaizen

Ask a natural question about a process, choose a company from accessible source metadata and optionally select a department. Kaizen shows documented local baseline, external comparator practices, proposed improvements, case studies, evidence links and limitations.

External search uses public company identity and bounded public topics. Authorized private passages support local analysis separately and are kept out of external search prompts. The report identifies Wikipedia research or Google Search grounding when the service returns its provider. Google research summaries are identified as provider-grounded text, not verbatim website quotations. Wikimedia article evidence instead shows the actual extracted quotation, Wikipedia contributor attribution, optional license, article revision and retrieval date. Local quotations are identified with document/page evidence. Source and license links are restricted to HTTPS without URL credentials.

Numeric charts display only returned values with valid evidence IDs, comparable metric/unit/reporting period and methodology. Missing values remain unavailable and are excluded from bars; signed values share a zero baseline. No confidence/performance scores or targets are fabricated. If comparable numbers are absent, the UI shows qualitative practice comparisons and missing-metric explanations. Proposals must be validated by process owners before use.

Kaizen allows 120 seconds, matching the backend's bounded research budget. Chat and Kaizen requests are not automatically retried. Request cancellation and principal changes discard late results. Kaizen state remains only in the current view/page session.

## API additions

| Route | Request / purpose |
| --- | --- |
| GET `/api/departments` | Public registry plus the requesting principal's role and department permissions |
| POST `/api/access/login` | `{username,password}` → reader Bearer session |
| GET `/api/access/session` | Verify employee session with Bearer token |
| POST `/api/access/logout` | Revoke employee session |
| POST `/api/chat` | Existing question/top_k/company plus department and optional `history:[{question}]`; optional Bearer principal |
| GET `/api/documents` | Optional Bearer principal; inaccessible private documents are excluded |
| POST `/api/admin/sources/pdf` | Existing file plus company, CSV department_ids, visibility and optional title |
| POST `/api/admin/sources/text` | Existing title/text plus company, department_ids array and visibility |
| POST `/api/admin/sources/metadata` | Admin Bearer; document and updated title/company/department_ids/visibility |
| POST `/api/kaizen` | `{question,company,department?,history?}` plus optional principal; structured evidence/comparison/improvement response |

Every privileged and private request omits cookies and uses no-store. Bearer credentials are permitted only over HTTPS or local development. Public health remains public. The proxy must forward the new routes and Authorization headers/preflights.

## Local verification

TypeScript, unit/component tests, the Vite production build and a local browser fixture test are run separately. The fixture test checks public catalogue exclusion, employee scoped chat and follow-ups, memory-only private history, logout clearing, source classification/entry, missing-metric Kaizen rendering and desktop/390px layouts. Fixtures are confined to task scratch files and tests; production code contains no canned answers or account credentials.

These local checks establish UI/contracts and privacy behavior. They do not establish deployed Gemini/search availability or the real-world accuracy of an improvement recommendation. Deployment validation must exercise the actual configured services.
