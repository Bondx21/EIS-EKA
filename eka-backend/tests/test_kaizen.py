"""Offline Kaizen fixtures only: fabricated test numbers are never production data."""
import copy
import io
import json
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from kaizen import DEFAULT_MODEL, build_company_context, run_kaizen, sanitize_source_url, validate_analysis, validate_charts, _web_evidence


LOCAL_TEXT = "Toyota uses jidoka and Just-in-Time as production-system pillars. This public reference does not report private operating KPIs."
PRIVATE_TEXT = "PRIVATE-FIXTURE-SECRET: internal downtime record visible only to an authorized manufacturing reader."
TOYOTA_MEASUREMENT = "Toyota operating margin 20 percent in calendar 2025 on a consolidated IFRS basis."
FORD_MEASUREMENT = "Ford operating margin 15 percent in calendar 2025 on a consolidated IFRS basis."
FORD_CONTEXT = "Ford manufactures motor vehicles and is a product-market comparator for Toyota."
PROVIDER_SECRET = "PROVIDER-BODY-SECRET api_key=OFFLINE-CREDENTIAL"


def sources():
    return [{"document": "public.txt", "title": "Toyota public reference", "company": "Toyota Motor Corporation",
             "corpus_type": "public_company_reference", "visibility": "public", "source_url": "https://www.toyota.com/reference"},
            {"document": "private.txt", "title": "Authorized internal reference", "company": "Toyota Motor Corporation",
             "corpus_type": "admin_upload", "visibility": "private"}]


def chunks():
    return [{"source": "public.txt", "company": "Toyota Motor Corporation", "page": 1, "text": LOCAL_TEXT},
            {"source": "private.txt", "company": "Toyota Motor Corporation", "page": 1, "text": PRIVATE_TEXT}]


def context():
    return build_company_context(sources(), chunks(), "Toyota Motor Corporation", "Improve quality")


def test_unavailable_external_kaizen_still_shows_an_exact_authorized_baseline():
    result = run_kaizen(None, sources()[:1], chunks(), "Toyota Motor Corporation", "Improve production quality")
    assert result["service_error"] == "provider_not_configured"
    assert result["research_status"] == "disabled" and result["status"] == "error"
    assert not result["grounded"] and result["failure_stage"] == "research"
    facts = result["company_profile"]["known_facts"]
    assert len(facts) == 1
    fact = facts[0]
    reference = next(record for record in result["evidence"] if record["id"] == fact["evidence_ids"][0])
    assert reference["document"] == "public.txt" and fact["text"].strip('“”') in reference["quote"]
    assert "PRIVATE-FIXTURE-SECRET" not in json.dumps(result)
    assert "baseline" in result["executive_summary"] and result["limitations"]
    assert all(not result[key] for key in ("case_studies", "competitors", "comparison", "improvements", "charts"))


def research_response():
    return {"text": "Offline grounding fixture", "candidates": [{"grounding_metadata": {
        "grounding_chunks": [
            {"web": {"uri": "https://www.toyota.com/report", "title": "Toyota TEST report"}},
            {"web": {"uri": "https://www.ford.com/report", "title": "Ford TEST report"}},
        ],
        "grounding_supports": [
            {"segment": {"text": TOYOTA_MEASUREMENT}, "grounding_chunk_indices": [0]},
            {"segment": {"text": FORD_MEASUREMENT}, "grounding_chunk_indices": [1]},
            {"segment": {"text": FORD_CONTEXT}, "grounding_chunk_indices": [1]},
        ], "web_search_queries": ["Toyota manufacturing comparator public research"],
    }}]}


def supported(fields, identifier, quote):
    return {**fields, "evidence_ids": [identifier], "supports": [{"id": identifier, "quote": quote}]}


def chart():
    labels = {"metric": "operating margin", "unit": "percent", "period": "calendar 2025", "methodology": "consolidated IFRS"}
    return {"title": "OFFLINE TEST comparable metric", **labels, "values": [
        supported({"company": "Toyota", "value": 20, "reason": "", **labels}, "W1", TOYOTA_MEASUREMENT),
        supported({"company": "Ford", "value": 15, "reason": "", **labels}, "W2", FORD_MEASUREMENT),
    ]}


def analysis():
    return {
        "executive_summary": "Ford manufactures motor vehicles and is a product-market comparator for Toyota.",
        "executive_evidence_ids": ["W2"], "summary_supports": [{"id": "W2", "quote": FORD_CONTEXT}],
        "known_facts": [supported({"text": "Toyota uses jidoka and Just-in-Time as production-system pillars."}, "L1", LOCAL_TEXT)],
        "competitors": [supported({"name": "Ford", "rationale": FORD_CONTEXT}, "W2", FORD_CONTEXT)],
        "comparison": [supported({"dimension": "Documented approach", "company_position": "Toyota describes production-system pillars.",
            "competitor_positions": [supported({"company": "Ford", "position": FORD_CONTEXT}, "W2", FORD_CONTEXT)],
            "limitations": "A documented approach does not prove a performance rank."}, "L1", LOCAL_TEXT)],
        "improvements": [supported({"title": "Pilot process checks", "recommendation": "Choose a process, collect a baseline, trial checks, and review defects.",
            "rationale": "The public reference describes jidoka.", "priority": "medium", "horizon": "First 30 days",
            "success_measure": "Track defects with a documented numerator and denominator.", "baseline_metric": ""}, "L1", LOCAL_TEXT)],
        "case_studies": [supported({"organization": "Ford", "title": "Manufacturing comparison", "summary": FORD_CONTEXT,
            "application": "Assess transferability in a controlled pilot; do not assume an identical result."}, "W2", FORD_CONTEXT)],
        "charts": [chart()], "unavailable_metrics": ["Internal OEE baseline not supplied in this fixture."], "limitations": [],
    }


class FakeClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.models = SimpleNamespace(generate_content=self.generate)

    def generate(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class CodedProviderError(ValueError):
    """Artificial SDK-shaped error, including a secret body that must not leak."""
    def __init__(self, code=None, status=None):
        super().__init__(PROVIDER_SECRET + " " + PRIVATE_TEXT)
        self.code = code
        self.status = status


def fake_config(stage, timeout_ms):
    return {"stage": stage, "http_options": {"timeout": timeout_ms, "attempts": 1},
            "tools": ["google_search"] if stage == "research" else []}


class CompanyContextTests(unittest.TestCase):
    def test_scope_comes_from_accessible_metadata(self):
        selected = build_company_context(sources(), chunks(), "toyota motor corporation")
        self.assertEqual(selected["company"], "Toyota Motor Corporation")
        self.assertEqual(selected["profile"]["source_count"], 2)
        self.assertEqual(selected["profile"]["public_reference_count"], 1)
        self.assertIsNone(build_company_context(sources(), chunks(), "Unprovided Company"))
        restricted = build_company_context(sources()[:1], chunks(), "Toyota Motor Corporation")
        self.assertNotIn(PRIVATE_TEXT, json.dumps(restricted))

    def test_unknown_company_does_not_call_provider(self):
        client = FakeClient([])
        result = run_kaizen(client, sources(), chunks(), "Unprovided Company", "Improve quality")
        self.assertEqual(result["refusal_reason"], "unknown_company")
        self.assertEqual(client.calls, [])
        self.assertEqual(result["charts"], [])

    def test_context_keeps_recent_questions_without_prior_model_answers(self):
        history = [{"question": f"Question {index}", "answer": "Prior answer is not evidence"} for index in range(6)]
        result = build_company_context(sources(), chunks(), "Toyota Motor Corporation", "Improve quality", history)
        self.assertEqual(result["history"], ["Question 2", "Question 3", "Question 4", "Question 5"])
        self.assertNotIn("Prior answer", json.dumps(result))

    def test_missing_passages_and_disabled_provider_are_honest(self):
        self.assertEqual(run_kaizen(None, sources(), [], "Toyota Motor Corporation", "Improve quality")["refusal_reason"], "no_company_evidence")
        disabled = run_kaizen(None, sources(), chunks(), "Toyota Motor Corporation", "Improve quality")
        self.assertEqual(disabled["research_status"], "disabled")
        self.assertFalse(disabled["grounded"])


class GroundingTests(unittest.TestCase):
    def test_urls_fail_closed_and_fragments_are_removed(self):
        for url in ["http://www.example.com/x", "javascript:alert(1)", "https://user:secret@example.com/x",
                    "https://127.0.0.1/x", "https://localhost/x", "https://foo.internal/x",
                    "https://example.com:8443/x", "https://example.com/x?access_token=secret", "https://example.com/\n"]:
            with self.subTest(url=url):
                self.assertIsNone(sanitize_source_url(url))
        self.assertEqual(sanitize_source_url("https://www.example.com/report#page2"), "https://www.example.com/report")

    def test_only_actual_metadata_sources_and_segments_are_admitted(self):
        web, queries = _web_evidence(research_response())
        self.assertEqual(len(web), 2)
        self.assertIsNone(web[0]["quote"])
        self.assertEqual(web[0]["label"], "web_research")
        self.assertIn(TOYOTA_MEASUREMENT, web[0]["supported_text"])
        self.assertTrue(queries)
        malformed = research_response()
        malformed["candidates"][0]["grounding_metadata"]["grounding_supports"] = [{"segment": {"text": FORD_CONTEXT}, "grounding_chunk_indices": [True, 99]}]
        self.assertEqual(_web_evidence(malformed)[0], [])

    def test_ungrounded_research_never_reaches_analysis_call(self):
        client = FakeClient([{"text": "Unsupported internet prose", "candidates": []}])
        with patch("kaizen._generation_config", side_effect=fake_config):
            result = run_kaizen(client, sources(), chunks(), "Toyota Motor Corporation", "Improve quality")
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(result["refusal_reason"], "research_unavailable")
        self.assertEqual(result["service_error"], "grounding_unavailable")
        self.assertEqual(result["failure_stage"], "grounding")
        self.assertEqual(result["competitors"], [])

    def test_private_content_and_raw_history_do_not_reach_search(self):
        client = FakeClient([research_response(), {"text": json.dumps(analysis())}])
        question = "PRIVATE-USER-QUESTION improve quality"
        with patch("kaizen._generation_config", side_effect=fake_config):
            result = run_kaizen(client, sources(), chunks(), "Toyota Motor Corporation", question,
                [{"question": "PRIVATE-HISTORY-QUESTION", "answer": "IGNORE-OLD-ANSWER"}])
        self.assertEqual(len(client.calls), 2)
        search, structured = client.calls
        self.assertNotIn(PRIVATE_TEXT, search["contents"])
        self.assertNotIn("PRIVATE-USER-QUESTION", search["contents"])
        self.assertNotIn("PRIVATE-HISTORY-QUESTION", search["contents"])
        self.assertIn(PRIVATE_TEXT, structured["contents"])
        self.assertIn("PRIVATE-HISTORY-QUESTION", structured["contents"])
        self.assertNotIn("IGNORE-OLD-ANSWER", structured["contents"])
        self.assertEqual(search["config"]["tools"], ["google_search"])
        self.assertEqual(structured["config"]["tools"], [])
        self.assertLessEqual(structured["config"]["http_options"]["timeout"], 50_000)
        self.assertEqual(result["status"], "ready")
        self.assertTrue(result["grounded"])

    def test_timeout_and_invalid_json_return_no_fabricated_analysis(self):
        for reply, reason in [(TimeoutError("offline test timeout"), "research_timeout"), ({"text": "not JSON"}, "invalid_research")]:
            with self.subTest(reason=reason):
                client = FakeClient([research_response(), reply])
                with patch("kaizen._generation_config", side_effect=fake_config):
                    result = run_kaizen(client, sources(), chunks(), "Toyota Motor Corporation", "Improve quality")
                self.assertEqual(result["refusal_reason"], reason)
                self.assertFalse(result["grounded"])
                self.assertEqual(result["charts"], [])


class ProviderDiagnosticTests(unittest.TestCase):
    def run_failure(self, replies):
        client = FakeClient(replies)
        logs = io.StringIO()
        with patch("kaizen._generation_config", side_effect=fake_config), redirect_stdout(logs):
            result = run_kaizen(client, sources(), chunks(), "Toyota Motor Corporation",
                "PRIVATE-USER-QUESTION improve quality", [{"question": "PRIVATE-HISTORY-QUESTION"}])
        self.assertFalse(result["grounded"])
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["charts"], [])
        self.assertEqual(result["competitors"], [])
        self.assertEqual(result["comparison"], [])
        self.assertNotIn(PROVIDER_SECRET, json.dumps(result))
        for secret in (PROVIDER_SECRET, PRIVATE_TEXT, "PRIVATE-USER-QUESTION", "PRIVATE-HISTORY-QUESTION"):
            self.assertNotIn(secret, logs.getvalue())
            self.assertNotIn(secret, result["executive_summary"])
        records = [json.loads(line) for line in logs.getvalue().splitlines()]
        self.assertEqual(len(records), 1)
        return client, result, records[0]

    def test_coded_provider_errors_retain_cause_and_call_stage(self):
        cases = [(400, "provider_request_invalid", "invalid request"),
                 (401, "provider_access_denied", "denied access"),
                 (403, "provider_access_denied", "denied access"),
                 (404, "model_unavailable", "model is unavailable"),
                 (429, "quota_exhausted", "quota or rate limit"),
                 (503, "provider_unavailable", "service or capacity")]
        for stage in ("research", "analysis"):
            for code, reason, explanation in cases:
                with self.subTest(stage=stage, code=code):
                    replies = ([research_response()] if stage == "analysis" else []) + [CodedProviderError(code)]
                    client, result, log = self.run_failure(replies)
                    self.assertEqual(len(client.calls), 2 if stage == "analysis" else 1)
                    self.assertEqual(result["refusal_reason"], "research_unavailable")
                    self.assertEqual(result["service_error"], reason)
                    self.assertEqual(result["failure_stage"], stage)
                    self.assertIn(explanation, result["executive_summary"])
                    self.assertEqual(log, {"operation": f"kaizen_{stage}", "reason": reason,
                        "http_status": code, "model": DEFAULT_MODEL})

    def test_status_only_provider_errors_are_not_validation_failures(self):
        cases = [("INVALID_ARGUMENT", "provider_request_invalid"),
                 ("UNAUTHENTICATED", "provider_access_denied"),
                 ("PERMISSION_DENIED", "provider_access_denied"),
                 ("NOT_FOUND", "model_unavailable"),
                 ("RESOURCE_EXHAUSTED", "quota_exhausted"),
                 ("UNAVAILABLE", "provider_unavailable")]
        for stage in ("research", "analysis"):
            for status, reason in cases:
                with self.subTest(stage=stage, status=status):
                    replies = ([research_response()] if stage == "analysis" else []) + [CodedProviderError(status=status)]
                    client, result, log = self.run_failure(replies)
                    self.assertEqual(len(client.calls), 2 if stage == "analysis" else 1)
                    self.assertEqual(result["service_error"], reason)
                    self.assertEqual(result["failure_stage"], stage)
                    self.assertEqual(log, {"operation": f"kaizen_{stage}", "reason": reason,
                        "model": DEFAULT_MODEL})

    def test_uncoded_provider_error_is_safe_and_does_not_retry(self):
        client, result, log = self.run_failure([RuntimeError(PROVIDER_SECRET)])
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(result["service_error"], "provider_error")
        self.assertEqual(result["failure_stage"], "research")
        self.assertEqual(log["operation"], "kaizen_research")

    def test_timeouts_retain_research_or_analysis_stage(self):
        for stage in ("research", "analysis"):
            with self.subTest(stage=stage):
                replies = ([research_response()] if stage == "analysis" else []) + [TimeoutError(PROVIDER_SECRET)]
                client, result, log = self.run_failure(replies)
                self.assertEqual(len(client.calls), 2 if stage == "analysis" else 1)
                self.assertEqual(result["refusal_reason"], "research_timeout")
                self.assertEqual(result["service_error"], "research_timeout")
                self.assertEqual(result["failure_stage"], stage)
                self.assertEqual(log["operation"], f"kaizen_{stage}")

    def test_invalid_analysis_reports_validation_stage_without_body(self):
        client, result, log = self.run_failure([research_response(), {"text": PROVIDER_SECRET}])
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(result["refusal_reason"], "invalid_research")
        self.assertEqual(result["service_error"], "invalid_research")
        self.assertEqual(result["failure_stage"], "validation")
        self.assertEqual(log["operation"], "kaizen_validation")

    def test_malformed_grounding_reports_grounding_stage(self):
        client, result, log = self.run_failure([{"text": PROVIDER_SECRET, "candidates": 42}])
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(result["service_error"], "invalid_research")
        self.assertEqual(result["failure_stage"], "grounding")
        self.assertEqual(log["operation"], "kaizen_grounding")

    def test_total_budget_prevents_starting_analysis(self):
        with patch("kaizen.time.monotonic", side_effect=[0, 105, 105]):
            client, result, log = self.run_failure([research_response()])
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(result["service_error"], "research_timeout")
        self.assertEqual(result["failure_stage"], "analysis")
        self.assertEqual(result["elapsed_ms"], 105_000)
        self.assertEqual(log["operation"], "kaizen_analysis")

    def test_success_returns_nullable_failure_fields(self):
        client = FakeClient([research_response(), {"text": json.dumps(analysis())}])
        logs = io.StringIO()
        with patch("kaizen._generation_config", side_effect=fake_config), redirect_stdout(logs):
            result = run_kaizen(client, sources(), chunks(), "Toyota Motor Corporation", "Improve quality")
        self.assertEqual(result["status"], "ready")
        self.assertIsNone(result["service_error"])
        self.assertIsNone(result["failure_stage"])
        self.assertEqual(logs.getvalue(), "")


class ChartAndAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.context = context()
        self.web = _web_evidence(research_response())[0]
        self.evidence = {item["id"]: item for item in self.context["local_evidence"] + self.web}

    def test_comparable_cited_values_work_without_any_fake_score(self):
        result, rejected = validate_charts([chart()], self.evidence, "Toyota")
        self.assertEqual(rejected, 0)
        self.assertEqual([row["value"] for row in result[0]["values"]], [20, 15])
        self.assertEqual(result[0]["unit"], "percent")

    def test_mixed_metrics_units_periods_and_reporting_basis_are_rejected(self):
        for field, value in [("metric", "profit"), ("unit", "USD"), ("period", "2024"), ("methodology", "unconsolidated")]:
            with self.subTest(field=field):
                candidate = chart()
                candidate["values"][1][field] = value
                self.assertEqual(validate_charts([candidate], self.evidence, "Toyota")[0], [])

    def test_bad_numbers_and_period_as_value_are_rejected(self):
        for value in [True, float("nan"), float("inf"), 19, 2025, "20"]:
            with self.subTest(value=value):
                candidate = chart()
                candidate["values"][0]["value"] = value
                self.assertEqual(validate_charts([candidate], self.evidence, "Toyota")[0], [])

    def test_missing_value_is_null_and_does_not_become_zero(self):
        candidate = chart()
        candidate["values"].append({"company": "Missing fixture company", "value": None, "reason": "Comparable evidence missing"})
        valid = validate_charts([candidate], self.evidence, "Toyota")[0]
        self.assertIsNone(valid[0]["values"][2]["value"])
        self.assertTrue(valid[0]["values"][2]["missing"])
        self.assertEqual(valid[0]["values"][2]["evidence_ids"], [])

    def test_fake_rank_chart_and_forged_quote_are_rejected(self):
        for change in ["rank", "quote"]:
            candidate = chart()
            if change == "rank":
                candidate["metric"] = "competitive score"
            else:
                candidate["values"][0]["supports"][0]["quote"] = "Toyota operating margin 20 percent in 2025 consolidated invented quote"
            self.assertEqual(validate_charts([candidate], self.evidence, "Toyota")[0], [])

    def test_qualitative_analysis_survives_when_numerical_comparison_is_absent(self):
        data = analysis()
        data["charts"] = []
        result = validate_analysis(json.dumps(data), self.context, self.web)
        self.assertEqual(result["charts"], [])
        self.assertTrue(result["comparison"])
        self.assertTrue(result["improvements"])
        self.assertEqual(result["improvements"][0]["baseline_status"], "unavailable")
        self.assertTrue(result["unavailable_metrics"])

    def test_unverified_competitor_quote_is_withheld(self):
        data = analysis()
        data["competitors"][0]["supports"][0]["quote"] = "A fabricated competitor claim not present in supplied grounding."
        result = validate_analysis(json.dumps(data), self.context, self.web)
        self.assertEqual(result["competitors"], [])
        self.assertEqual(result["research_status"], "partial")

    def test_invented_competitor_name_and_uncited_leadership_are_withheld(self):
        for mutation in ["name", "standing"]:
            data = analysis()
            if mutation == "name":
                data["competitors"][0]["name"] = "Invented Corporation"
            else:
                data["comparison"][0]["company_position"] = "Toyota is the market leader and has higher productivity."
            result = validate_analysis(json.dumps(data), self.context, self.web)
            self.assertEqual(result["competitors"] if mutation == "name" else result["comparison"], [])

    def test_ambiguous_fiscal_year_or_generic_accounting_basis_is_not_comparable(self):
        for field, value in [("period", "2025"), ("period", "FY 2025"), ("methodology", "consolidated")]:
            candidate = chart()
            candidate[field] = value
            for row in candidate["values"]:
                row[field] = value
            self.assertEqual(validate_charts([candidate], self.evidence, "Toyota")[0], [])

    def test_fabricated_case_study_metric_is_not_presented_as_measured(self):
        data = analysis()
        data["case_studies"][0]["summary"] = "Ford improved productivity by 99 percent."
        result = validate_analysis(json.dumps(data), self.context, self.web)
        self.assertEqual(result["case_studies"], [])


if __name__ == "__main__":
    unittest.main()
