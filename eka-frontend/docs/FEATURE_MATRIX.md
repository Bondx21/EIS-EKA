# Feature matrix

Code is prepared locally; deployment status is recorded separately in VALIDATION.md.

| Area | Implemented | Runtime requirement |
| --- | --- | --- |
| Brand/design |Custom EKA SVG monogram/lockup, uppercase full name, charcoal/light/system themes,7 responsive views. |Static dashboard deployment. |
| Answers |Real API calls, safe formatted text, valid citation navigation, compact evidence status and technical details. |Updated Gemini backend; no independent frontend verification. |
| Retrieval |Paragraph/page-aware chunks, title-aware BM25 plus semantic search, company scope and exact evidence quotations. |Configured server embeddings/generation. |
| Real references |4 attributed Toyota public sources, versions/checksums/official links and18 benchmark cases. |Companion source folder included in backend repository. |
| Database |SQLite source bytes/provenance/chunks/vectors and operational audit; coherent backup. |Persistent DB path, one backend instance. |
| Admin/source entry |Server-enforced ID/password sessions, PDF/text ingestion, logout/expiry and actual indexing status. |Server hash/key configuration and proxy forwarding. |
| Catalogue |Actual names/companies/database counts/status/provenance and search. |Updated catalogue endpoint. |
| History/feedback |Actual responses saved locally, company/API provenance, search/clear/delete. |Browser storage; no server feedback/history endpoint. |
| Department scope |Current general scope remains explicit. |Department filtering needs separate implementation. |
| Analytics |Live health plus browser-local measurements. |Organization/user adoption metrics still need endpoints. |
| Employee/document permissions |Not added by the admin-write feature. |Identity/document authorization for confidential deployments. |
| OCR/remote URL ingestion |Not included. |Separate ingestion capabilities. |
