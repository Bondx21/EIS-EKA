"""Controlled encyclopedia fixtures, never production evidence or network calls."""
import copy
import json
from types import SimpleNamespace
import pytest
import wiki_research
from kaizen import run_kaizen, validate_analysis
from test_kaizen import context, sources, chunks, analysis, LOCAL_TEXT

COMPANY = 'Toyota Motor Corporation is an automotive manufacturer producing motor vehicles.'
PEER = 'Ford Motor Company is an automotive manufacturer producing motor vehicles.'
CASE = 'NUMMI was an automobile manufacturing plant where workers received training in teamwork and production quality.'


def evidence():
    return [dict(id=f'W{index}', label='web_research', source_kind='wikimedia_article',
                 title=title, canonical_title=title, entity_role=role, quote=quote, supported_text=None,
                 url=f'https://en.wikipedia.org/w/index.php?oldid={index}', document=None, page=None)
            for index, title, role, quote in [(1, 'Toyota', 'company', COMPANY),
                (2, 'Ford Motor Company', 'comparator', PEER), (3, 'NUMMI', 'case_study', CASE)]]


def payload():
    value = analysis()
    value['charts'] = []
    value['executive_summary'] = 'Toyota uses jidoka and Just-in-Time as production-system pillars.'
    value['executive_evidence_ids'] = ['L1']
    value['summary_supports'] = [{'id': 'L1', 'quote': LOCAL_TEXT}]
    value['competitors'] = [{'name': 'Ford Motor Company', 'rationale': 'Both organizations manufacture motor vehicles.',
        'evidence_ids': ['W1', 'W2'], 'supports': [{'id': 'W1', 'quote': COMPANY}, {'id': 'W2', 'quote': PEER}]}]
    value['comparison'][0]['competitor_positions'] = [{'company': 'Ford Motor Company', 'position': 'Ford manufactures motor vehicles.',
        'evidence_ids': ['W2'], 'supports': [{'id': 'W2', 'quote': PEER}]}]
    value['case_studies'] = [{'organization': 'NUMMI', 'title': 'Training and teamwork', 'summary': CASE,
        'application': 'Consider a measured training pilot; outcomes remain to be tested.', 'evidence_ids': ['W3'],
        'supports': [{'id': 'W3', 'quote': CASE}]}]
    return value


def test_actual_company_and_comparator_industry_quotes_and_case_are_required():
    result = validate_analysis(json.dumps(payload()), context(), evidence())
    assert result['grounded'] and result['competitors'][0]['name'] == 'Ford Motor Company'
    assert result['case_studies'][0]['organization'] == 'NUMMI' and result['charts'] == []
    assert 'Wikipedia' in ' '.join(result['limitations'])


@pytest.mark.parametrize('change', ['different_industry', 'missing_company_support', 'generic_case'])
def test_article_existence_or_proposed_role_does_not_establish_comparison_or_case(change):
    entries, value = evidence(), payload()
    if change == 'different_industry':
        entries[1]['quote'] = 'Ford Motor Company develops computer software.'
        value['competitors'][0]['supports'][1]['quote'] = entries[1]['quote']
        expected = 'competitors'
    elif change == 'missing_company_support':
        value['competitors'][0]['evidence_ids'] = ['W2']
        value['competitors'][0]['supports'] = value['competitors'][0]['supports'][1:]
        expected = 'competitors'
    else:
        entries[2]['canonical_title'] = 'Lean manufacturing'
        expected = 'case_studies'
    result = validate_analysis(json.dumps(value), context(), entries)
    assert result[expected] == []


def test_wikimedia_mode_runs_one_remaining_no_tools_analysis_with_authorized_context(monkeypatch):
    calls = []
    def research(client, local_context, model, deadline):
        assert deadline > 0
        calls.append(('proposal', local_context))
        return {'company_identity_verified': True, 'research_sources': evidence(), 'limits': ['Controlled fixture.']}
    monkeypatch.setattr(wiki_research, 'research_wikimedia', research)
    def generate(**options):
        calls.append(('analysis', options))
        return SimpleNamespace(text=json.dumps(payload()))
    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate))
    result = run_kaizen(client, sources(), chunks(), 'Toyota Motor Corporation', 'Improve production', research_mode='wikimedia')
    assert result['grounded'] and result['research_provider'] == 'wikimedia'
    assert [stage for stage, _ in calls] == ['proposal', 'analysis']
    assert calls[-1][1]['config'].tools is None
    assert calls[-1][1]['config'].http_options.timeout <= 45000
    assert calls[-1][1]['config'].http_options.retry_options.attempts == 1
    assert 'PRIVATE-FIXTURE-SECRET' in calls[-1][1]['contents']


def test_unverified_public_company_stops_before_analysis(monkeypatch):
    monkeypatch.setattr(wiki_research, 'research_wikimedia', lambda *a, **k: {
        'company_identity_verified': False, 'research_sources': evidence(), 'service_error': 'wikimedia_company_unverified'})
    def fail(**options):
        raise AssertionError('No analysis is allowed for an unverified company')
    client = SimpleNamespace(models=SimpleNamespace(generate_content=fail))
    result = run_kaizen(client, sources(), chunks(), 'Toyota Motor Corporation', 'Improve production', research_mode='wikimedia')
    assert not result['grounded'] and result['service_error'] == 'wikimedia_company_unverified'
