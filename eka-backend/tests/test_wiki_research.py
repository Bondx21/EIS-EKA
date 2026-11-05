"""Offline Wikimedia fixtures only; no real HTTP or Gemini requests."""
import copy
import io
import json
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import wiki_research as wiki

PRIVATE = "PRIVATE-QUESTION-HISTORY-PASSAGE-SECRET"
PROVIDER_BODY = "SECRET-PROVIDER-BODY api_key=OFFLINE-KEY"
TOYOTA_TEXT = "Toyota Motor Corporation is a Japanese automotive manufacturer that produces cars and trucks."
FORD_TEXT = "Ford Motor Company is an American automotive manufacturer that produces cars and trucks."
CASE_TEXT = "NUMMI was a manufacturing company. Toyota trained workers in process quality and teamwork before reopening the plant."


def context():
    return {"company": "Toyota Motor Corporation", "themes": ["quality", PRIVATE],
        "question": PRIVATE, "history": [PRIVATE], "profile": {"private_data": PRIVATE},
        "local_evidence": [{"title": "Public Toyota reference", "quote": "Toyota describes jidoka and its production system.",
            "visibility": "public", "corpus_type": "public_company_reference"},
            {"title": PRIVATE, "quote": PRIVATE, "visibility": "private", "corpus_type": "admin_upload"}]}


def proposal(titles=None):
    return {"text": json.dumps({"titles": titles if titles is not None else [
        {"title": "Ford Motor Company", "entity_role": "comparator"},
        {"title": "NUMMI", "entity_role": "case_study"}]})}


def metadata(extra=None, company_missing=False):
    pages = [{"pageid": 1, "ns": 0, "title": "Toyota", "contentmodel": "wikitext", "lastrevid": 101},
             {"pageid": 2, "ns": 0, "title": "Ford Motor Company", "contentmodel": "wikitext", "lastrevid": 102},
             {"pageid": 3, "ns": 0, "title": "NUMMI", "contentmodel": "wikitext", "lastrevid": 103}]
    if company_missing:
        pages[0]["missing"] = True
    return {"query": {"redirects": [{"from": "Toyota Motor Corporation", "to": "Toyota"}],
        "pages": pages if extra is None else extra}}


def article(title="Toyota", pageid=1, revision=101, text=TOYOTA_TEXT):
    return {"id": pageid, "title": title, "content_model": "wikitext",
        "latest": {"id": revision, "timestamp": "2026-01-01T00:00:00Z"},
        "license": {"title": "Creative Commons Attribution-Share Alike 4.0",
            "url": "https://creativecommons.org/licenses/by-sa/4.0/deed.en"},
        "html": "<html><head><script>" + PRIVATE + "</script></head><body><p>" + text +
            "</p><h2>Documented approach</h2><p>Workers used quality checks and teamwork as part of the documented manufacturing approach.</p></body></html>"}


class FakeClock:
    def __init__(self):
        self.now = 0

    def __call__(self):
        return self.now


class FakeClient:
    def __init__(self, reply=None, clock=None, seconds=0):
        self.reply = reply if reply is not None else proposal()
        self.calls = []
        self.clock = clock
        self.seconds = seconds
        self.models = SimpleNamespace(generate_content=self.generate)

    def generate(self, **kwargs):
        self.calls.append(kwargs)
        if self.clock:
            self.clock.now += self.seconds
        if isinstance(self.reply, Exception):
            raise self.reply
        return copy.deepcopy(self.reply)


class FakeTransport:
    def __init__(self, replies=None, clock=None, seconds=0):
        self.replies = list(replies if replies is not None else [metadata(), article(),
            article("Ford Motor Company", 2, 102, FORD_TEXT), article("NUMMI", 3, 103, CASE_TEXT)])
        self.calls = []
        self.clock = clock
        self.seconds = seconds

    def get_json(self, url, deadline, maximum_bytes):
        self.calls.append({"url": url, "deadline": deadline, "maximum_bytes": maximum_bytes})
        if self.clock:
            self.clock.now += self.seconds
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return copy.deepcopy(reply)


def fake_config(timeout_ms):
    return {"tools": [], "timeout": timeout_ms, "attempts": 1}


class ProviderError(ValueError):
    def __init__(self, code):
        super().__init__(PROVIDER_BODY)
        self.code = code


class ResearchTests(unittest.TestCase):
    def setUp(self):
        with wiki._cache_lock:
            wiki._cache.clear()

    def run_research(self, client=None, transport=None, data=None, clock=None, deadline=None):
        client = client or FakeClient()
        transport = transport or FakeTransport()
        clock = clock or FakeClock()
        with patch("wiki_research._proposal_config", side_effect=fake_config):
            result = wiki.research_wikimedia(client, context() if data is None else data,
                transport=transport, clock=clock, deadline=deadline)
        return result, client, transport

    def test_public_only_proposal_and_requests_exclude_private_inputs(self):
        result, client, transport = self.run_research()
        self.assertTrue(result["company_identity_verified"])
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0]["config"], {"tools": [], "timeout": 35_000, "attempts": 1})
        self.assertIn("Toyota describes jidoka", client.calls[0]["contents"])
        self.assertNotIn(PRIVATE, client.calls[0]["contents"])
        self.assertNotIn(PRIVATE, json.dumps(transport.calls))
        self.assertNotIn(PRIVATE, json.dumps(result))
        self.assertEqual(len(transport.calls), 4)

    def test_actual_evidence_retains_quote_revision_license_and_roles(self):
        result, _, _ = self.run_research()
        self.assertEqual(result["research_status"], "available")
        self.assertEqual([item["id"] for item in result["research_sources"]], ["W1", "W2", "W3"])
        self.assertEqual([item["entity_role"] for item in result["research_sources"]], ["company", "comparator", "case_study"])
        for item in result["research_sources"]:
            self.assertEqual(item["label"], "web_research")
            self.assertEqual(item["source_kind"], "wikimedia_article")
            self.assertIsNone(item["supported_text"])
            self.assertEqual(item["evidence_basis"], "fetched_article_excerpt")
            self.assertEqual(item["source_revision"], item["revision"])
            self.assertEqual(item["canonical_title"], item["title"])
            self.assertEqual(item["fetched_at"], item["retrieved_at"])
            self.assertIn("oldid=" + str(item["revision"]), item["url"])
            self.assertEqual(item["attribution"], "Wikipedia contributors")
            self.assertIn("creativecommons.org/licenses/by-sa", item["license"]["url"])
        self.assertIn(TOYOTA_TEXT, result["research_sources"][0]["quote"])
        self.assertIn("lookup_intent", result["research_sources"][1]["role_verification"])

    def test_only_selected_company_canonical_page_receives_company_role(self):
        client = FakeClient(proposal([{"title": "Ford Motor Company", "entity_role": "company"}]))
        result, _, transport = self.run_research(client, FakeTransport([metadata(), article()]))
        self.assertEqual([item["entity_role"] for item in result["research_sources"]], ["company"])
        self.assertEqual([item["canonical_title"] for item in result["research_sources"] if item["entity_role"] == "company"], ["Toyota"])
        self.assertEqual(parse_qs(urlsplit(transport.calls[0]["url"]).query)["titles"], ["Toyota Motor Corporation"])

    def test_company_alias_does_not_consume_the_last_implemented_case_slot(self):
        # A bounded legacy six-item reply includes an unnecessary company alias.
        # The five additional articles must all survive the six-article cap.
        proposed = [{"title": "Toyota", "entity_role": "company"},
                    {"title": "Ford Motor Company", "entity_role": "comparator"},
                    {"title": "Honda", "entity_role": "comparator"},
                    {"title": "Automotive industry", "entity_role": "industry"},
                    {"title": "Kaizen", "entity_role": "method"},
                    {"title": "NUMMI", "entity_role": "case_study"}]
        additional = proposed[1:]
        pages = [metadata()["query"]["pages"][0]] + [
            {"pageid": index + 2, "ns": 0, "title": item["title"], "contentmodel": "wikitext", "lastrevid": index + 102}
            for index, item in enumerate(additional)]
        texts = [FORD_TEXT, 'Honda is an automotive manufacturing company producing cars and trucks.',
                 'The automotive industry involves manufacturing motor vehicles and components.',
                 'Kaizen describes a continuous improvement method used in manufacturing processes.', CASE_TEXT]
        replies = [metadata(extra=pages), article()] + [
            article(page["title"], page["pageid"], page["lastrevid"], text)
            for page, text in zip(pages[1:], texts)]
        result, client, transport = self.run_research(FakeClient(proposal(proposed)), FakeTransport(replies))
        requested = parse_qs(urlsplit(transport.calls[0]["url"]).query)["titles"][0].split("|")
        self.assertEqual(requested, ['Toyota Motor Corporation'] + [item['title'] for item in additional])
        self.assertEqual(len(requested), 6)
        self.assertEqual(len(result["research_sources"]), 6)
        self.assertEqual(result["research_sources"][-1]["canonical_title"], "NUMMI")
        self.assertEqual(result["research_sources"][-1]["entity_role"], "case_study")
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(len(transport.calls), 7)

    def test_redirect_to_a_different_company_does_not_verify_selected_identity(self):
        data = metadata()
        data["query"]["redirects"] = [{"from": "Toyota Motor Corporation", "to": "Ford Motor Company"}]
        result, _, transport = self.run_research(transport=FakeTransport([data, article("Ford Motor Company", 2, 102, FORD_TEXT)]))
        self.assertFalse(result["company_identity_verified"])
        self.assertEqual(result["research_sources"], [])
        self.assertEqual(len(transport.calls), 2)

    def test_missing_explicit_public_context_starts_no_work(self):
        for data in [None, {}, {"company": "Toyota", "local_evidence": None},
                     {"company": "Toyota", "local_evidence": context()["local_evidence"][1:]}]:
            with self.subTest(data=data):
                result, client, transport = self.run_research(data={} if data is None else data)
                self.assertFalse(result["company_identity_verified"])
                self.assertEqual(result["research_sources"], [])
                self.assertEqual(client.calls, [])
                self.assertEqual(transport.calls, [])

    def test_missing_or_disambiguation_company_is_honest_and_not_fetched(self):
        for flag in ["missing", "invalid", "disambiguation", "namespace"]:
            data = metadata()
            first = data["query"]["pages"][0]
            if flag == "disambiguation":
                first["pageprops"] = {"disambiguation": ""}
            elif flag == "namespace":
                first["ns"] = 1
            else:
                first[flag] = True
            result, _, transport = self.run_research(transport=FakeTransport([data]))
            self.assertEqual(result["service_error"], "wikimedia_company_unverified")
            self.assertFalse(result["company_identity_verified"])
            self.assertEqual(result["research_sources"], [])
            self.assertEqual(len(transport.calls), 1)

    def test_candidate_names_never_become_facts_without_actual_articles(self):
        client = FakeClient(proposal([{"title": "Invented Corp", "entity_role": "comparator"}]))
        data = metadata(extra=[metadata()["query"]["pages"][0], {"title": "Invented Corp", "missing": True}])
        result, _, transport = self.run_research(client, FakeTransport([data, article()]))
        self.assertTrue(result["company_identity_verified"])
        self.assertEqual(result["research_status"], "partial")
        self.assertNotIn("Invented Corp", json.dumps(result))
        self.assertEqual(len(transport.calls), 2)

    def test_untrusted_urls_namespaces_and_secret_titles_never_become_requests(self):
        bad = ["https://evil.example/a?token=secret", "File:Secret", "../private", "Foo|Bar", "Foo\nSecret"]
        result, _, transport = self.run_research(FakeClient(proposal(bad)), FakeTransport([metadata(), article()]))
        query = parse_qs(urlsplit(transport.calls[0]["url"]).query)
        self.assertEqual(query["titles"], ["Toyota Motor Corporation"])
        self.assertTrue(result["company_identity_verified"])
        self.assertEqual(len(transport.calls), 2)

    def test_at_most_six_articles_including_selected_company(self):
        names = ["Test company " + str(index) for index in range(6)]
        pages = [metadata()["query"]["pages"][0]] + [{"pageid": index + 2, "ns": 0, "title": name,
            "contentmodel": "wikitext", "lastrevid": index + 102} for index, name in enumerate(names[:5])]
        replies = [metadata(extra=pages), article()] + [article(page["title"], page["pageid"], page["lastrevid"],
            page["title"] + " is a manufacturing company making products for documented industrial markets.") for page in pages[1:]]
        result, client, transport = self.run_research(FakeClient(proposal(names)), FakeTransport(replies))
        query = parse_qs(urlsplit(transport.calls[0]["url"]).query)
        self.assertEqual(len(query["titles"][0].split("|")), 6)
        self.assertEqual(len(result["research_sources"]), 6)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(len(transport.calls), 7)

    def test_provider_failures_are_safe_and_never_retried(self):
        cases = [(400, "provider_request_invalid"), (401, "provider_access_denied"),
                 (403, "provider_access_denied"), (404, "model_unavailable"),
                 (429, "quota_exhausted"), (503, "provider_unavailable")]
        for code, reason in cases:
            with self.subTest(code=code), redirect_stdout(io.StringIO()) as output:
                result, client, transport = self.run_research(FakeClient(ProviderError(code)))
                self.assertEqual(result["service_error"], reason)
                self.assertEqual(len(client.calls), 1)
                self.assertEqual(transport.calls, [])
                self.assertEqual(result["research_sources"], [])
                self.assertNotIn(PROVIDER_BODY, output.getvalue())
                self.assertNotIn(PRIVATE, output.getvalue())

    def test_invalid_proposal_never_reaches_http(self):
        for reply in [{"text": "not JSON"}, {"text": "[]"}, {"text": "{}"},
                      proposal(["A"] * 7), {"text": json.dumps({"titles": [], "facts": PROVIDER_BODY})}]:
            with self.subTest(reply=reply):
                result, client, transport = self.run_research(FakeClient(reply))
                self.assertEqual(result["service_error"], "wikimedia_titles_invalid")
                self.assertEqual(len(client.calls), 1)
                self.assertEqual(transport.calls, [])
                self.assertNotIn(PROVIDER_BODY, json.dumps(result))

    def test_rate_limit_after_verified_company_returns_partial_without_retry(self):
        transport = FakeTransport([metadata(), article(), wiki.ResearchError("wikimedia_rate_limited")])
        result, client, transport = self.run_research(transport=transport)
        self.assertEqual(result["service_error"], "wikimedia_rate_limited")
        self.assertEqual(result["research_status"], "partial")
        self.assertEqual(len(result["research_sources"]), 1)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(len(transport.calls), 3)

    def test_company_fetch_failure_returns_no_candidate_evidence(self):
        result, _, transport = self.run_research(transport=FakeTransport([metadata(), wiki.ResearchError("wikimedia_article_missing")]))
        self.assertFalse(result["company_identity_verified"])
        self.assertEqual(result["research_sources"], [])
        self.assertEqual(len(transport.calls), 2)

    def test_wrong_article_identity_and_invalid_revision_metadata_are_rejected(self):
        for field, value in [("title", "Different entity"), ("id", 999), ("html", ""),
                             ("latest", {"id": True, "timestamp": "2026-01-01T00:00:00Z"}),
                             ("license", {"title": "Bad", "url": "https://evil.example/license"})]:
            with self.subTest(field=field):
                broken = article()
                broken[field] = value
                result, _, _ = self.run_research(transport=FakeTransport([metadata(), broken]))
                self.assertFalse(result["company_identity_verified"])
                self.assertEqual(result["research_sources"], [])

    def test_non_corporate_article_does_not_verify_company_or_comparator(self):
        fruit = article(text="Toyota is a fruit used in fictional offline fixture recipes and dishes rather than an operating organization.")
        result, _, _ = self.run_research(transport=FakeTransport([metadata(), fruit]))
        self.assertEqual(result["service_error"], "wikimedia_company_unverified")
        self.assertEqual(result["research_sources"], [])
        non_company = article("Ford Motor Company", 2, 102, "Ford Motor Company is a fictional book title in an offline fixture about gardens and fruit.")
        result, _, _ = self.run_research(transport=FakeTransport([metadata(), article(), non_company, article("NUMMI", 3, 103, CASE_TEXT)]))
        self.assertEqual([item["title"] for item in result["research_sources"]], ["Toyota", "NUMMI"])
        self.assertEqual(result["research_status"], "partial")

    def test_parser_removes_scripts_navigation_tables_and_reference_markers(self):
        parser = wiki._Paragraphs()
        parser.feed("<script>" + PRIVATE + "</script><table><tr><td><p>" + PRIVATE + "</p></td></tr></table>" +
            "<div class='hatnote'><p>" + PRIVATE + "</p></div><h2>Quality</h2><p>Toyota &amp; partners use <b>quality checks</b> in their manufacturing processes.<sup>[99]</sup></p>")
        self.assertEqual(parser.paragraphs, [{"section": "Quality", "text": "Toyota & partners use quality checks in their manufacturing processes."}])

    def test_revision_keyed_cache_reuses_only_actual_article_evidence(self):
        first, _, _ = self.run_research()
        second, client, transport = self.run_research(transport=FakeTransport([metadata()]))
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(first["research_sources"], second["research_sources"])
        self.assertNotIn(PRIVATE, repr(wiki._cache))

    def test_cache_is_bounded_expires_and_returns_independent_copies(self):
        for index in range(wiki.CACHE_MAX_ENTRIES + 1):
            wiki._cache_put((index, index), {"title": str(index)}, 0)
        self.assertEqual(len(wiki._cache), wiki.CACHE_MAX_ENTRIES)
        self.assertIsNone(wiki._cache_get((0, 0), 0))
        value = wiki._cache_get((1, 1), 0)
        value["title"] = "mutated"
        self.assertEqual(wiki._cache_get((1, 1), 0)["title"], "1")
        self.assertIsNone(wiki._cache_get((1, 1), wiki.CACHE_TTL_SECONDS))

    def test_insufficient_total_budget_prevents_provider_and_http_calls(self):
        result, client, transport = self.run_research(deadline=60)
        self.assertEqual(result["service_error"], "research_timeout")
        self.assertEqual(client.calls, [])
        self.assertEqual(transport.calls, [])

    def test_proposal_overrun_stops_before_network_retrieval(self):
        clock = FakeClock()
        result, client, transport = self.run_research(FakeClient(clock=clock, seconds=36), clock=clock)
        self.assertEqual(result["service_error"], "research_timeout")
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(transport.calls, [])

    def test_malformed_or_boolean_metadata_never_creates_evidence(self):
        data = metadata()
        data["query"]["pages"][0]["ns"] = False
        for reply in [{"error": {"info": PROVIDER_BODY}}, {"query": {"pages": [], "redirects": None}}, data]:
            with self.subTest(reply=reply):
                result, _, transport = self.run_research(transport=FakeTransport([reply]))
                self.assertFalse(result["company_identity_verified"])
                self.assertEqual(result["research_sources"], [])
                self.assertEqual(len(transport.calls), 1)
                self.assertNotIn(PROVIDER_BODY, json.dumps(result))

    def test_shorter_shared_deadline_reduces_proposal_budget(self):
        result, client, transport = self.run_research(deadline=90)
        self.assertEqual(client.calls[0]["config"]["timeout"], 20_000)
        self.assertEqual(transport.calls[0]["deadline"], 20)
        self.assertEqual(result["remaining_analysis_ms"], 45_000)

    def test_retrieval_deadline_stops_before_article_requests(self):
        clock = FakeClock()
        result, client, transport = self.run_research(clock=clock, transport=FakeTransport([metadata()], clock, seconds=21))
        self.assertEqual(result["service_error"], "wikimedia_timeout")
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(result["research_sources"], [])


class FakeResponse:
    def __init__(self, body=b'{}', url=wiki.API_URL + '?action=query', content_type="application/json", content_length=None, clock=None):
        self.body = body
        self.url = url
        self.status = 200
        self.headers = {"Content-Type": content_type}
        if content_length is not None:
            self.headers["Content-Length"] = str(content_length)
        self.clock = clock

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def geturl(self):
        return self.url

    def read(self, size):
        if self.clock:
            self.clock.now += 1
        value, self.body = self.body[:size], self.body[size:]
        return value


class FakeOpener:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def open(self, request, timeout):
        self.calls.append((request, timeout))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class TransportTests(unittest.TestCase):
    def test_only_fixed_https_read_routes_are_allowed(self):
        opener = FakeOpener(FakeResponse())
        transport = wiki.WikimediaTransport(clock=FakeClock(), opener=opener)
        for url in ["http://en.wikipedia.org/w/api.php?action=query", "https://evil.example/w/api.php?action=query",
                    "https://user:secret@en.wikipedia.org/w/api.php?action=query", "https://en.wikipedia.org:444/w/api.php?action=query",
                    "https://en.wikipedia.org/w/api.php?action=edit", "https://en.wikipedia.org/wiki/Toyota",
                    "https://en.wikipedia.org/w/api.php?action=query&token=secret"]:
            with self.subTest(url=url), self.assertRaises(wiki.ResearchError):
                transport.get_json(url, 20)
        self.assertEqual(opener.calls, [])

    def test_redirects_to_arbitrary_hosts_or_routes_are_blocked(self):
        handler = wiki._FixedHostRedirects()
        request = Request(wiki.REST_URL + "Toyota/with_html")
        for target in ["https://evil.example/x", "http://en.wikipedia.org/x", "https://en.wikipedia.org/wiki/Toyota"]:
            with self.subTest(target=target), self.assertRaises(wiki.ResearchError):
                handler.redirect_request(request, None, 301, "Redirect", {}, target)
        safe = handler.redirect_request(request, None, 301, "Redirect", {}, wiki.REST_URL + "Toyota_Motor_Corporation/with_html")
        self.assertTrue(wiki._allowed_request_url(safe.full_url))

    def test_meaningful_user_agent_short_timeout_and_no_authentication(self):
        opener = FakeOpener(FakeResponse())
        transport = wiki.WikimediaTransport(clock=FakeClock(), opener=opener)
        self.assertEqual(transport.get_json(wiki.API_URL + "?action=query", 20), {})
        request, timeout = opener.calls[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.get_header("User-agent"), wiki.USER_AGENT)
        self.assertNotIn("Authorization", dict(request.header_items()))
        self.assertLessEqual(timeout, 2.5)

    def test_header_and_stream_size_limits_are_enforced(self):
        for response in [FakeResponse(content_length=100), FakeResponse(body=b"a" * 30)]:
            transport = wiki.WikimediaTransport(clock=FakeClock(), opener=FakeOpener(response))
            with self.assertRaises(wiki.ResearchError) as caught:
                transport.get_json(wiki.API_URL + "?action=query", 20, 20)
            self.assertEqual(caught.exception.reason, "wikimedia_response_too_large")

    def test_total_transfer_limit_is_enforced_across_requests(self):
        opener = FakeOpener(FakeResponse())
        transport = wiki.WikimediaTransport(clock=FakeClock(), opener=opener)
        transport.bytes_read = wiki.MAX_TOTAL_BYTES
        with self.assertRaises(wiki.ResearchError) as caught:
            transport.get_json(wiki.API_URL + "?action=query", 20)
        self.assertEqual(caught.exception.reason, "wikimedia_response_too_large")
        self.assertEqual(opener.calls, [])

    def test_elapsed_deadline_during_body_read_is_enforced(self):
        clock = FakeClock()
        transport = wiki.WikimediaTransport(clock=clock, opener=FakeOpener(FakeResponse(clock=clock)))
        with self.assertRaises(wiki.ResearchError) as caught:
            transport.get_json(wiki.API_URL + "?action=query", 1)
        self.assertEqual(caught.exception.reason, "wikimedia_timeout")

    def test_http_failures_return_codes_without_body_or_retry(self):
        for code, expected in [(404, "wikimedia_article_missing"), (429, "wikimedia_rate_limited"), (503, "wikimedia_unavailable")]:
            opener = FakeOpener(HTTPError(wiki.API_URL + "?action=query", code, PROVIDER_BODY, {}, None))
            transport = wiki.WikimediaTransport(clock=FakeClock(), opener=opener)
            with self.subTest(code=code), self.assertRaises(wiki.ResearchError) as caught:
                transport.get_json(wiki.API_URL + "?action=query", 20)
            self.assertEqual(caught.exception.reason, expected)
            self.assertNotIn(PROVIDER_BODY, str(caught.exception))
            self.assertEqual(len(opener.calls), 1)

    def test_invalid_content_type_json_shape_and_final_host_are_rejected(self):
        for response in [FakeResponse(content_type="text/html"), FakeResponse(body=b"[]"),
                         FakeResponse(body=b"not JSON"), FakeResponse(url="https://evil.example/a")]:
            transport = wiki.WikimediaTransport(clock=FakeClock(), opener=FakeOpener(response))
            with self.subTest(response=response), self.assertRaises(wiki.ResearchError):
                transport.get_json(wiki.API_URL + "?action=query", 20)


if __name__ == "__main__":
    unittest.main()
