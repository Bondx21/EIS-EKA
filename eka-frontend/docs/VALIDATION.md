# Actual validation — refined EKA, 4 November 2026

## Department and Kaizen upgrade — 5 November 2026

The new frontend was checked separately from the historical release below. Strict TypeScript passed; 122 tests across 11 files passed using installed Vitest/jsdom with Node 26 web-storage disabled for worker compatibility. These include Wikimedia quotation/provenance rendering, valid and unsafe optional license URLs, metadata aliases, actual research-provider labels and unchanged Google research-summary labeling. The production Vite build passed with 64 modules. The normal configuration-bundling command remains affected by this host's esbuild parent-directory sandbox limitation; inline equivalent configuration was used without changing production logic.

A local headless browser fixture test verified public-source exclusion, employee sign-in and scoped chat, bounded follow-up questions, no private answer/excerpt storage, logout clearing including a delayed private response, preserved public history, administrator source metadata/entry, Kaizen evidence and missing-metric presentation, and 1440px desktop/390px mobile layouts without horizontal overflow or runtime errors. Screenshots use explicit QA fixtures confined to scratch scripts; they do not show real research results or fabricated production data.

This local validation does not establish deployed model/search accuracy or service credentials. Deployment validation is recorded by the task performing deployment. The earlier release results below are historical.

No remote dashboard, backend or proxy was deployed. Original supplied files and credentials were preserved.

| Check | Actual result |
| --- | --- |
| Frontend | TypeScript passed;94 tests passed across9 files; production Vite build passed with53modules. |
| Backend |64 tests passed, plus8 unittest subtests. Includes SQLite restart/rollback/backup, auth/limits, scope, provenance, malformed embeddings, invalid citations/quotes and structured refusals. |
| Proxy |5 Node tests passed; actual route/CORS/bearer/multipart/error checks. |
| Real documents |Two official Toyota PDFs downloaded and checksum-validated:9pages/797383bytes and24pages/958033bytes. Two attributed short official-page briefs complete the4-source pack. |
| Starter database |SQLite integrity checked;4 actual source blobs and provenance,0 synthetic embeddings. Gemini indexing remains required before it reports indexed. |
| Retrieval benchmark |66 actual passages; expected evidence pages and all benchmark terms found in top5 BM25 results for14/14 answerable cases. Four unsupported cases are documented separately. |
| Browser |Real local FastAPI/SQLite with actual public source bytes passed brand, supported-response contract, honest refusal, company/provenance, catalogue/search, admin login/logout,7views and dark/light/390pxmobile checks. No runtime errors. |
| Visual QA |Desktop welcome, compact refusal, actual source catalogue and mobile screenshots inspected. Custom EKA SVG identity retained in header/sidebar/assistant/favicon. |
| Live Gemini |Not run for this release; no server credential was read or copied. Answer accuracy and real hybrid semantic ranking must be evaluated after deployment with the configured server key. |

The browser test harness used deterministic embeddings and a structured response fixture ONLY in work/. Production app code has no canned answers. Screenshot counts are actual temporary SQLite rows/passages; screenshots demonstrate local UI/API behavior, not remote activation or measured model accuracy.

The delivered starter database stores public documents without fabricated vectors. The deployed API builds embeddings from those authoritative source bytes. Public-source provenance, publication/retrieval dates and unknown internal procedures remain explicit. The original Gemini flow has been refined to one structured generation request with strict reference/exact-quote checks; it is not described as unchanged.

Programmatic Vite/Vitest runners bypassed this host's configuration-bundling sandbox limitation while using installed tooling. Tests emitted existing FastAPI startup/TestClient deprecation notices, with no failures. Normal scripts/configuration are included.

See ../../REFINED_SETUP.md for deployment/persistent storage and the source pack's retrieval-evaluation.json for reproducible benchmark results. Retrieval recall is not model-answer accuracy.
