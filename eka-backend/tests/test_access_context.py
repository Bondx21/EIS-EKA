"""Language fragments, persisted scopes and private-reader isolation."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
import pytest

from test_admin import api, password_hash, PASSWORD
from admin_security import ReaderAuth
from answering import answer_prompt, validate_answer
from departments import accessible_source, normalize_department, normalize_departments
from knowledge_store import KnowledgeStore, SourceRecord
from retrieval import question_context, hybrid_rank


def test_fragments_and_acronyms_preserve_actual_topic():
    query, _ = question_context('JIT production')
    assert 'Just-in-Time' in query and 'production' in query
    chunks = [{'text': 'Just-in-Time makes only what is needed when needed.', 'department_ids': ['production']},
              {'text': 'Finance reports quarterly budgets.', 'department_ids': ['finance']}]
    assert hybrid_rank(query, chunks, [.1, .1], department='production')[0]['chunk'] == chunks[0]


def test_followup_uses_prior_question_not_answer():
    query, history = question_context('What are its advantages?', [{'question': 'What is JIT production?', 'answer': 'Untrusted invented facts'}])
    assert 'What is JIT production?' in query and 'invented' not in query
    assert history == ['What is JIT production?']
    query, _ = question_context('Explain supplier confidentiality', [{'question': 'What is JIT production?'}])
    assert 'Prior question' not in query
    prompt = answer_prompt('What are its advantages?', [{'source': 't.txt', 'text': 'Evidence text.', 'page': 1, 'section': 'TPS'}], history=history)
    assert 'NOT\nevidence' in prompt and 'Previous model answers' in prompt


def test_department_registry_and_reader_filter_are_finite():
    assert normalize_department('Human Resources') == 'hr'
    assert normalize_departments(['Production', 'production']) == ('production',)
    with pytest.raises(ValueError):
        normalize_department('all-private-departments')
    source = {'department_ids': ['finance', 'safety'], 'visibility': 'private'}
    reader = {'role': 'reader', 'department_ids': ['safety']}
    assert accessible_source(source, reader, 'safety')
    assert not accessible_source(source, reader, 'finance')
    assert not accessible_source(source, {'role': 'public'})
    assert accessible_source(source, {'role': 'admin'}, 'finance')
    assert accessible_source({**source, 'visibility': 'public'}, {'role': 'public'}, 'finance')


def test_v1_migration_preserves_source_bytes_and_real_vectors(tmp_path):
    database = tmp_path / 'v1.sqlite3'
    store = KnowledgeStore(database)
    source = SourceRecord('tps.txt', b'Toyota production details.', title='Toyota Production System', company='Toyota', corpus_type='public_company_reference')
    chunks = [{'source': 'tps.txt', 'text': 'Toyota production details.', 'page': 1}]
    store.append_source(source, chunks, [[1, 0, 0]], 'real-fixture-model', 3)
    before = store.load_snapshot('real-fixture-model', 3)
    with closing(sqlite3.connect(database)) as connection:
        connection.execute('ALTER TABLE sources DROP COLUMN department_ids')
        connection.execute('ALTER TABLE sources DROP COLUMN visibility')
        connection.execute('PRAGMA user_version=1')
        connection.commit()
    migrated = KnowledgeStore(database)
    assert migrated.load_sources()[0].content == source.content
    after = migrated.load_snapshot('real-fixture-model', 3)
    assert after[1] == before[1] == [[1.0, 0.0, 0.0]]
    assert migrated.catalogue()[0]['visibility'] == 'public'
    assert 'production' in migrated.catalogue()[0]['department_ids']
    assert migrated.counts() == {'documents': 1, 'indexed_sections': 1}
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute('PRAGMA user_version').fetchone()[0] == 2


def configure_readers(api, password_hash):
    api.monkeypatch.setenv('READER_ACCOUNTS_JSON', json.dumps([
        {'username': 'fixture-safety', 'password_hash': password_hash, 'department_ids': ['safety']},
        {'username': 'fixture-finance', 'password_hash': password_hash, 'department_ids': ['finance']}]))
    api.main.reader_auth = ReaderAuth()
    response = api.client.post('/api/access/login', json={'username': 'fixture-safety', 'password': PASSWORD})
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    return {'Authorization': 'Bearer ' + response.json()['access_token']}


def add_private(api, department, text):
    response = api.client.post('/api/admin/sources/text', headers=api.auth,
        json={'title': department + ' fixture policy', 'company': 'Fixture Company', 'text': text, 'department_ids': [department]})
    assert response.status_code == 200
    return response.json()['document']


def test_private_catalogue_chat_reader_expiry_and_admin_access(api, password_hash):
    safety = add_private(api, 'safety', 'Safety staff must inspect every machine guard before production.')
    finance = add_private(api, 'finance', 'Finance approval threshold is confidential fixture-only information.')
    auth = configure_readers(api, password_hash)
    assert api.client.get('/api/documents').json()['catalogue'] == []
    catalogue = api.client.get('/api/documents', headers=auth).json()['catalogue']
    assert [item['document'] for item in catalogue] == [safety]
    assert all(item['document'] != finance for item in catalogue)
    assert len(api.client.get('/api/documents', headers=api.auth).json()['catalogue']) == 2
    assert api.client.get('/api/documents?department=finance', headers=auth).json()['catalogue'] == []
    captured = []
    decision = {'supported': True, 'answer': 'Inspect machine guards. [S1]', 'supports': [{'source_id': 'S1', 'quote': 'inspect every machine guard'}], 'missing_information': ''}
    def generate(**kwargs):
        captured.append(kwargs['contents'])
        return SimpleNamespace(text=json.dumps(decision))
    api.monkeypatch.setattr(api.main, 'client', SimpleNamespace(models=SimpleNamespace(generate_content=generate)))
    response = api.client.post('/api/chat', headers=auth, json={'question': 'machine guards', 'department': 'safety', 'company': 'Fixture Company'}).json()
    assert response['grounded'] and response['department_scope'] == 'safety'
    assert response['sources'][0]['document'] == safety
    assert 'confidential' not in captured[0]
    assert api.client.post('/api/access/logout', headers=auth).status_code == 200
    assert api.client.get('/api/documents', headers=auth).status_code == 401
    assert api.client.post('/api/admin/sources/text', headers=auth, json={'title': 'Policy', 'text': 'Unauthorized ingestion should fail.'}).status_code == 401


def test_shared_proxy_peer_does_not_mix_reader_identity_or_login_buckets(api, password_hash):
    safety_auth = configure_readers(api, password_hash)
    for _ in range(4):
        assert api.client.post('/api/access/login', json={'username': 'fixture-safety', 'password': PASSWORD}).status_code == 200
    assert api.client.post('/api/access/login', json={'username': 'fixture-safety', 'password': PASSWORD}).status_code == 429
    finance = api.client.post('/api/access/login', json={'username': 'fixture-finance', 'password': PASSWORD})
    assert finance.status_code == 200
    assert finance.json()['department_ids'] == ['finance']
    safety_session = api.client.get('/api/access/session', headers=safety_auth).json()
    assert safety_session['username'] == 'fixture-safety' and safety_session['department_ids'] == ['safety']


def test_metadata_changes_scope_without_replacing_bytes_or_vectors(api):
    document = add_private(api, 'safety', 'Fixture personnel must inspect machine guards before operating.')
    before_bytes = api.main.store.load_sources()[0].content
    before_vectors = api.main.store.load_snapshot(api.main.EMBEDDING_MODEL, api.main.EMBEDDING_DIM)[1]
    assert api.client.post('/api/admin/sources/metadata', json={'document': document, 'visibility': 'public'}).status_code == 401
    response = api.client.post('/api/admin/sources/metadata', headers=api.auth,
        json={'document': document, 'company': 'Updated Fixture', 'department_ids': ['quality'], 'visibility': 'public'})
    assert response.status_code == 200
    catalogue = api.client.get('/api/documents?department=quality').json()['catalogue']
    assert catalogue[0]['company'] == 'Updated Fixture' and catalogue[0]['department_ids'] == ['quality']
    assert api.main.store.load_sources()[0].content == before_bytes
    assert api.main.store.load_snapshot(api.main.EMBEDDING_MODEL, api.main.EMBEDDING_DIM)[1] == before_vectors
    assert api.client.get('/api/documents?department=safety').json()['catalogue'] == []


def test_history_rejects_model_answers_and_oversized_context(api):
    assert api.client.post('/api/chat', json={'question': 'Explain JIT', 'history': [{'question': 'TPS?', 'answer': 'Invented fact'}]}).status_code == 422
    assert api.client.post('/api/chat', json={'question': 'Explain JIT', 'history': [{'question': 'x' * 2000}] * 4}).status_code == 422


def test_blank_quote_cannot_prove_evidence():
    raw = json.dumps({'supported': True, 'answer': 'Invented claim. [S1]', 'supports': [{'source_id': 'S1', 'quote': ' ' * 20}]})
    with pytest.raises(ValueError):
        validate_answer(raw, [{'text': 'Actual source text contains valid words.'}])


def test_reader_configuration_fails_closed(monkeypatch):
    monkeypatch.setenv('READER_ACCOUNTS_JSON', '[{"username":"bad"}]')
    auth = ReaderAuth()
    assert not auth.accounts and auth.configuration_error
    with pytest.raises(Exception) as error:
        auth.login('bad', 'wrong-password', 'fixture')
    assert error.value.status_code == 503
