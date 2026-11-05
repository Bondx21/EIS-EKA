# Feature matrix

Code is prepared locally; deployment status is recorded separately in VALIDATION.md.

| Area | Implemented | Runtime requirement |
| --- | --- | --- |
| Brand/design |Deployed animated EKA identity, charcoal/light/system themes and eight responsive views. |Static dashboard deployment. |
| Answers |Real API calls, safe formatted text, valid citation navigation, compact evidence status and technical details. |Updated Gemini backend; no independent frontend verification. |
| Retrieval |Paragraph/page-aware chunks, title-aware BM25 plus semantic search, company scope and exact evidence quotations. |Configured server embeddings/generation. |
| Real references |4 attributed Toyota public sources, versions/checksums/official links and18 benchmark cases. |Companion source folder included in backend repository. |
| Database |SQLite source bytes/provenance/chunks/vectors and operational audit; coherent backup. |Persistent DB path, one backend instance. |
| Admin/source entry |Server-enforced ID/password sessions, PDF/text ingestion, logout/expiry and actual indexing status. |Server hash/key configuration and proxy forwarding. |
| Catalogue |Actual names/companies/database counts/status/provenance and search. |Updated catalogue endpoint. |
| History/feedback |Public responses saved locally; signed-in responses, excerpts and feedback remain in memory. Company/API provenance, search/clear/delete. |Browser storage for public history; no server feedback/history endpoint. |
| Department scope |Real server registry, accessible source counts, company/department selectors and source classification. |Updated metadata and retrieval routes. |
| Analytics |Live health plus browser measurements; signed-in measurements clear with the access session. |Organization/user adoption metrics still need endpoints. |
| Employee/document permissions |Private sources restricted to assigned employee departments or administrators; public references open. |Actual server-configured employee accounts and updated authorization. |
| Kaizen |Cited company baseline, public external cases, comparator practices and proposed improvements; missing numeric data remains unavailable. |Configured server models/search; actual comparable evidence. |
| OCR/remote URL ingestion |Not included. |Separate ingestion capabilities. |
