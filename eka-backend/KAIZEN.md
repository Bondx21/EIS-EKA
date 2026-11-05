# Kaizen strategic analysis

The deployed default is `EKA_KAIZEN_RESEARCH_PROVIDER=wikimedia`; the optional `google_search` mode below remains supported. Wikimedia mode uses one 35-second no-tools public title-proposal call, up to 20 seconds for six verified articles from fixed official Wikipedia HTTPS endpoints, then one 45-second no-tools analysis call with five seconds reserved for validation. It needs no Google Search allowance, honors Wikimedia throttling, and keeps a bounded public revision cache. Private excerpts and raw questions/history never enter the title-proposal or HTTP steps.

Model-proposed titles and lookup roles are not evidence. The selected company's corporate identity must be verified in the fetched article; comparator company and industry/product overlap must be supported by both cited articles. Cases need an actual implemented organization example; generic technique articles remain background. W evidence in this mode contains literal extracted quotations with revision permalinks, retrieval dates, attribution and actual Creative Commons license metadata. This is distinct from Google provider-grounded generated research text.

Kaizen is separate from the document-only EKA answer flow. It combines accessible company reference passages with cited public research, offers qualitative competitor comparisons and practical improvement proposals, and produces numerical charts only when comparable observations pass validation. The selected company comes from actual authorized SQLite source metadata; the initial public source pack identifies Toyota Motor Corporation. Policy and philosophy references establish documented approaches, rather than operating performance, financial standing, or a market rank.

## Integration contract

The API integration owns authentication, department selection, request validation, and rate/concurrency limits. It must pass **only source catalogue rows and passages the current principal may access** into:

```python
run_kaizen(client, sources, chunks, company, question,
           conversation_context=None, model="gemini-3.1-flash-lite",
           research_mode="wikimedia")
```

`sources` contains actual source metadata: `document`, `title`, `company`, `source_url`, `published_at`, `corpus_type`, `visibility`, and department metadata. `chunks` contains `source`/`document`, `company`, `text`, `page`, and related source metadata. Source-record objects or dictionaries are accepted. Prior context consists of at most four **questions only**; prior generated answers are not treated as evidence. The module does not load a broader store, inspect credentials, import `main`, or widen access.

The caller integrates `POST /api/kaizen` with a request containing `question`, `company`, optional `department`, and `history: [{question}]`. It may set the returned `department_scope` to the authorized chosen department. Run this synchronous provider work in FastAPI's threadpool. A route-level rate limit and concurrency guard bound repeated requests; do not automatically retry generic provider failures.

`GEMINI_KAIZEN_MODEL` is an independent server setting, default `gemini-3.1-flash-lite`, a stable model supporting Google Search grounding and structured outputs. The application passes this setting to both Kaizen stages, including safe refusal paths, and reports it as `kaizen_model` in `/api/health`. Ordinary chat generation settings are separate. Changing this explicit configuration does not add quota retries or automatic model switching inside Kaizen.

Every response contains `status`, `grounded`, `question`, `company`, `department_scope`, `research_status`, `refusal_reason`, nullable `service_error` and `failure_stage`, `executive_summary`, `executive_evidence_ids`, `company_profile`, and the arrays `competitors`, `comparison`, `improvements`, `case_studies`, `charts`, `unavailable_metrics`, `limitations`, and `evidence`.

| Field | Meaning |
|---|---|
| `status` | `ready`, `refused`, or `error` |
| `research_status` | `available`, `partial`, `unavailable`, or `disabled` |
| `service_error` | Safe failure cause: provider model/quota/access/request/service errors, `research_timeout`, `invalid_research`, `grounding_unavailable`, or `provider_not_configured`; null on successful analysis |
| `failure_stage` | `research`, `grounding`, `analysis`, or `validation`; null when no stage failed |
| `grounded` | Validated substantive analysis exists; improvement ideas remain proposals, not measured outcomes |
| `company_profile` | Actual company/source counts, reference coverage, locally cited `known_facts`, and explicit performance/scope limits |
| `competitors` | `{name,rationale,evidence_ids}`; name must occur in the cited public research support |
| `comparison` | `{dimension,company_position,competitor_positions:[{company,position,evidence_ids}],limitations,evidence_ids}` |
| `improvements` | `{title,recommendation,rationale,priority,horizon,success_measure,baseline_status,baseline_metric,proposal:true,outcome_status,evidence_ids}` |
| `case_studies` | `{organization,title,summary,application,application_status,evidence_ids}`; application is a proposed transfer, not a guaranteed result |
| `charts` | `{title,metric,unit,period,methodology,evidence_basis,values:[{company,value,evidence_ids,missing,reason?}]}` |
| `evidence` | `{id,label,title,url,document,page,quote,supported_text,...}` with explicit provenance labels |

Known failure reasons are `unknown_company`, `no_company_evidence`, `research_unavailable`, `research_timeout`, and `invalid_research`. Missing or invalid research produces honest empty arrays and guidance, rather than placeholder comparisons or chart values. The frontend can still show available company reference metadata.

Provider exceptions call `generation.diagnostic` with operations such as `kaizen_research` or `kaizen_analysis`. Logs contain only the operation, mapped reason, integer HTTP status when present, and bounded model identifier. Exception strings, response bodies, prompts, passages, questions, history, and credentials are excluded. Coded SDK exceptions are classified before uncoded validation errors, even if the SDK error subclasses `ValueError`. Provider failures retain `refusal_reason=research_unavailable` and expose a safe `service_error` with a readable stage-specific summary:

| Provider response | `service_error` |
|---|---|
| 404 / `NOT_FOUND` | `model_unavailable` |
| 429 / `RESOURCE_EXHAUSTED` | `quota_exhausted` |
| 401/403 / `UNAUTHENTICATED`/`PERMISSION_DENIED` | `provider_access_denied` |
| 400 / `INVALID_ARGUMENT` | `provider_request_invalid` |
| 5xx / `UNAVAILABLE` | `provider_unavailable` |
| Other uncoded provider exception | `provider_error` |

Timeouts and malformed generated evidence retain their existing refusal reasons, add the matching `service_error`, and identify the failing stage. No exception causes an extra provider call or model fallback inside Kaizen.

## Privacy and provider grounding

At most two provider calls run:

1. Google Search grounded public research receives the selected public company identity, finite topic categories derived from the question, and only passages whose source is explicitly a public company reference with public visibility. **Private passages, raw user questions, prior questions, and prior answers are excluded from this call.** The module never fetches arbitrary URLs or implements a URL browser.
2. A structured analysis call **without search/browsing tools** receives the principal-authorized local passages, the user's question/prior questions, and actual provider-grounded public research segments with known evidence IDs. Private passages can inform this no-tools analysis within the caller's existing provider/access authorization.

Both calls have a per-call timeout of at most 50 seconds, explicit SDK retry attempts of one, and bounded output tokens. The overall budget is 105 seconds, with an honest timeout/error result to fit the frontend's 120-second wait. The SDK must support per-call `GenerateContentConfig.http_options`; the implementation uses `types.HttpOptions(timeout=..., retry_options=types.HttpRetryOptions(attempts=1))`. The configured client supplies credentials on the server; this module never reads or returns them.

Local L IDs carry literal checked source passages and document/page metadata. Web W IDs come only from Google's actual grounding chunks/supports. Only sanitized public HTTPS links without embedded credentials, secret query parameters, local/IP hosts, or unsafe ports are admitted. A web evidence item's `supported_text` is **provider-grounded generated text**, rather than an independently fetched original website quotation; its `quote` is null. Local and web support remain separate labels in the UI. Items require exact copied support excerpts and valid evidence IDs. Provider grounding and literal quotation checks do not replace independent editorial/semantic review of every strategic claim.

## Numerical comparison rules

Charts are optional. Empty charts are expected when the supplied research lacks comparable observations. A chart needs at least two distinct cited organizations and the same metric, unit, explicit calendar/reporting period, and reporting definition. Financial ratios/revenue/profit retain an explicit accounting basis such as IFRS/GAAP; a generic “consolidated” label does not make differing accounting bases comparable. Bare year/FY labels are rejected because companies can have different fiscal periods.

Each non-null value repeats the chart definitions, has a finite actual number, cites a checked excerpt containing the organization/metric/unit/period/definition, and binds that number to the unit near the named metric. A reporting year elsewhere in the excerpt cannot become the chart's value. Mixed definitions, uncited values, fabricated rank/score metrics, duplicate organizations, imputed values, booleans, NaN/infinity, or ambiguous periods reject the whole chart. Missing entries stay null with an explanatory reason, rather than becoming zero. The code performs no currency/unit conversions or score calculations.

Qualitative comparison and specific pilot recommendations remain useful when charts are absent. Current private OEE, defect/scrap rates, downtime, costs, staff workload, and ROI baselines must remain unavailable unless actual authorized comparable evidence establishes them. A public strategy document's aspirations do not supply those measurements. Case-study outcomes do not prove that an improvement will reproduce the same outcome locally.

## Validation status

`tests/test_kaizen.py` contains **offline fixtures only**; all numeric and grounding-response fixtures are explicitly artificial test data and are never starter documents or production responses. Twenty-seven tests passed using the bundled Python runtime, covering company/access scope, recent questions without prior model answers, private content exclusion from Search, no-tools analysis, bounded provider calls, missing grounding, safe URLs, forged source quotes, invented comparator names/leadership, malformed responses/timeouts, comparable figures, mixed units/definitions/periods, ambiguous fiscal periods/accounting bases, null gaps, and numerical case-study inventions. Diagnostics fixtures exercise coded 400/401/403/404/429/503 and status-only errors at both provider stages, validation/grounding/timeouts, no additional calls, deadline enforcement, and exclusion of fake secrets/private research inputs from logs and summaries. No real provider request, F: edit, or deployment was made by the Kaizen implementation agent. Live research quality and actual SDK/provider interoperability still need a server-runtime smoke check.
