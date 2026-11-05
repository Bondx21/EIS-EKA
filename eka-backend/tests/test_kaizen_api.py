"""API-level research context never broadens private knowledge access."""
import threading
from concurrent.futures import ThreadPoolExecutor
import pytest
from test_admin import api, password_hash
from test_access_context import add_private, configure_readers
from kaizen import _base_response


def public_source(api):
    response = api.client.post('/api/admin/sources/text', headers=api.auth,
        json={'title': 'Public fixture production', 'company': 'Public Fixture',
              'text': 'Public Fixture uses inspectable documented production processes.',
              'department_ids': ['production'], 'visibility': 'public'})
    assert response.status_code == 200
    return response.json()['document']


def fake_research(api, captures):
    def run(client, sources, chunks, company, question, conversation_context=None, model=None, research_mode=None):
        captures.append({'sources': sources, 'chunks': chunks, 'company': company, 'history': conversation_context, 'model': model, 'research_mode': research_mode})
        result = _base_response(company, question)
        result['executive_summary'] = 'Controlled fixture analysis; no live research.'
        return result
    api.monkeypatch.setattr(api.main, 'run_kaizen', run)


def test_kaizen_public_reader_admin_and_department_context_isolation(api, password_hash):
    public = public_source(api)
    safety = add_private(api, 'safety', 'Safety fixture operators must inspect guards before production starts.')
    finance = add_private(api, 'finance', 'Confidential finance fixture budgets are restricted to finance staff.')
    reader = configure_readers(api, password_hash)
    captures = []
    fake_research(api, captures)
    body = {'question': 'Improve production quality', 'company': 'Public Fixture', 'department': 'production'}
    response = api.client.post('/api/kaizen', json=body)
    assert response.status_code == 200 and response.json()['department_scope'] == 'production'
    assert {item['document'] for item in captures[-1]['sources']} == {public}
    assert {item['source'] for item in captures[-1]['chunks']} == {public}
    assert captures[-1]['model'] == api.main.KAIZEN_MODEL
    assert api.main.KAIZEN_MODEL == 'gemini-3.1-flash-lite'
    private_body = {'question': 'Improve guard inspection', 'company': 'Fixture Company', 'department': 'safety',
                    'history': [{'question': 'What is our safety procedure?'}]}
    response = api.client.post('/api/kaizen', headers=reader, json=private_body)
    assert response.status_code == 200
    assert {item['document'] for item in captures[-1]['sources']} == {safety}
    assert {item['source'] for item in captures[-1]['chunks']} == {safety}
    assert captures[-1]['history'] == private_body['history']
    assert finance not in str(captures[-1]) and 'Confidential' not in str(captures[-1])
    response = api.client.post('/api/kaizen', headers=api.auth, json={**private_body, 'department': None})
    assert response.status_code == 200
    assert {item['document'] for item in captures[-1]['sources']} == {safety, finance}


def test_unknown_private_company_refuses_without_provider_access(api):
    add_private(api, 'finance', 'A restricted finance fixture with private company context exists.')
    response = api.client.post('/api/kaizen', json={'question': 'Compare productivity', 'company': 'Fixture Company'})
    assert response.status_code == 200
    body = response.json()
    assert body['refusal_reason'] == 'unknown_company' and not body['grounded']
    assert body['evidence'] == [] and body['company_profile']['source_count'] == 0
    assert not api.main.KAIZEN_GLOBAL_ATTEMPTS
    assert api.client.post('/api/kaizen', headers={'Authorization': 'Bearer fake'}, json={'question': 'Compare productivity', 'company': 'Fixture Company'}).status_code == 401


def test_kaizen_budgets_are_account_based_and_anonymous_has_only_global_cap(api):
    public_source(api)
    captures = []
    fake_research(api, captures)
    body = {'question': 'Improve production quality', 'company': 'Public Fixture'}
    for _ in range(3):
        assert api.client.post('/api/kaizen', headers=api.auth, json=body).status_code == 200
    limited = api.client.post('/api/kaizen', headers=api.auth, json=body)
    assert limited.status_code == 429 and int(limited.headers['retry-after']) > 0
    # Shared proxy peer does not collapse anonymous visitors into the admin bucket.
    assert api.client.post('/api/kaizen', json=body).status_code == 200
    for _ in range(16):
        assert api.client.post('/api/kaizen', json=body).status_code == 200
    assert api.client.post('/api/kaizen', json=body).status_code == 429
    assert len(captures) == 20


def test_kaizen_two_concurrent_calls_and_release_after_completion(api):
    public_source(api)
    release = threading.Event()
    two_running = threading.Event()
    lock = threading.Lock()
    entered = []
    def run(client, sources, chunks, company, question, conversation_context=None, model=None, research_mode=None):
        with lock:
            entered.append(question)
            if len(entered) == 2:
                two_running.set()
        assert release.wait(5)
        result = _base_response(company, question)
        result['executive_summary'] = 'Controlled concurrent fixture.'
        return result
    api.monkeypatch.setattr(api.main, 'run_kaizen', run)
    body = {'question': 'Improve production quality', 'company': 'Public Fixture'}
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(api.client.post, '/api/kaizen', json=body)
        second = executor.submit(api.client.post, '/api/kaizen', json=body)
        try:
            assert two_running.wait(5)
            assert api.client.post('/api/kaizen', json=body).status_code == 429
        finally:
            release.set()
        assert first.result(timeout=5).status_code == second.result(timeout=5).status_code == 200
    assert api.main.KAIZEN_CONCURRENCY.acquire(blocking=False)
    api.main.KAIZEN_CONCURRENCY.release()


def test_health_counts_exclude_private_activity_for_public_and_wrong_department(api, password_hash):
    public_source(api)
    add_private(api, 'safety', 'Safety fixture operators must inspect every production guard.')
    add_private(api, 'finance', 'Confidential finance fixture budgets stay inside finance sources.')
    reader = configure_readers(api, password_hash)
    public = api.client.get('/api/health').json()
    safety = api.client.get('/api/health', headers=reader).json()
    admin = api.client.get('/api/health', headers=api.auth).json()
    assert public['status'] == safety['status'] == admin['status'] == 'ok'
    assert (public['documents'], safety['documents'], admin['documents']) == (1, 2, 3)
    assert (public['database']['sources'], safety['database']['sources'], admin['database']['sources']) == (1, 2, 3)
    assert public['kaizen_model'] == api.main.KAIZEN_MODEL


def test_kaizen_model_is_independent_of_chat_configuration(api):
    public_source(api)
    api.monkeypatch.setattr(api.main, 'KAIZEN_MODEL', 'fixture-configured-search-model')
    api.monkeypatch.setattr(api.main, 'GENERATION_MODEL', 'fixture-separate-chat-model')
    api.monkeypatch.setattr(api.main, 'KAIZEN_RESEARCH_PROVIDER', 'google_search')
    captures = []
    fake_research(api, captures)
    response = api.client.post('/api/kaizen', json={'question': 'Improve production quality', 'company': 'Public Fixture'})
    assert response.status_code == 200
    assert captures[-1]['model'] == 'fixture-configured-search-model'
    assert captures[-1]['research_mode'] == 'google_search'
    health = api.client.get('/api/health').json()
    assert health['kaizen_model'] == 'fixture-configured-search-model'
    assert health['generation_model'] == 'fixture-separate-chat-model'
    assert health['kaizen_research_provider'] == 'google_search'
