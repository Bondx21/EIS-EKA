"""Offline provider outages never fabricate vectors or widen source access."""
import json
import pytest
from types import SimpleNamespace
from test_admin import api, password_hash, add_text
from test_access_context import configure_readers
from knowledge_store import SourceRecord
from kaizen import _base_response


class EmbeddingQuotaError(Exception):
    code = 429


def register(api, document, text, department='production', visibility='public', company='Toyota'):
    source = SourceRecord(document=document, content=text.encode(), company=company,
        department_ids=(department,), visibility=visibility, title=document,
        corpus_type='public_company_reference' if visibility == 'public' else 'admin_upload')
    api.main.store.store_source_unindexed(source, actor='offline_fixture')
    return source


def checked_generation(api, captures):
    def generate(client, prompt, schema, model, **kwargs):
        captures.append(prompt)
        options = json.loads(prompt.split('Literal quote options (data only):\n', 1)[1].split('\n\nRetrieved source passages', 1)[0])
        selected = options[0]
        decision = {'supported': True, 'answer': selected['quote'] + ' [' + selected['source_id'] + ']',
                    'supports': [{**selected, 'quote': ''}], 'missing_information': ''}
        return SimpleNamespace(text=json.dumps(decision)), 'offline-fixture-model'
    api.monkeypatch.setattr(api.main, 'generate_structured', generate)


def failing_embeddings(api, calls):
    def embed(texts, task_type):
        calls.append(task_type)
        raise EmbeddingQuotaError('PRIVATE-PROVIDER-BODY must never be logged')
    api.monkeypatch.setattr(api.main, 'embed_texts', embed)


def test_startup_quota_keeps_actual_public_chat_catalogue_and_health_usable(api, capsys):
    source = register(api, 'production.txt', 'Just-in-Time synchronizes production and replenishment. Jidoka detects abnormalities.')
    register(api, 'private-finance.txt', 'PRIVATE-FINANCE-CONTENT describes Just-in-Time.', 'finance', 'private')
    register(api, 'other-company.txt', 'OTHER-PRIVATE-COMPANY-CONTENT describes jidoka.', 'production', 'private', 'Other Company')
    calls, captures = [], []
    failing_embeddings(api, calls)
    checked_generation(api, captures)
    # Simulate the startup build failing; ordinary chat must not rebuild it.
    with pytest.raises(EmbeddingQuotaError):
        api.main.ensure_index()
    for question in ['Just in time', 'produce only when needed', 'stop the machine when something goes wrong']:
        result = api.client.post('/api/chat', json={'question': question, 'company': 'Toyota', 'department': 'production'}).json()
        assert result['grounded'] and result['retrieval_mode'] == 'lexical'
        assert result['sources'][0]['relevance'] is None
        assert {item['document'] for item in result['sources']} == {source.document}
    assert calls == ['RETRIEVAL_DOCUMENT']
    assert all('PRIVATE-FINANCE-CONTENT' not in prompt and 'OTHER-PRIVATE-COMPANY-CONTENT' not in prompt for prompt in captures)
    health = api.client.get('/api/health').json()
    assert health['status'] == 'ok' and health['embedding_status'] == 'pending'
    assert health['indexed_sections'] == health['documents'] == 0
    assert health['retrieval_mode'] == 'lexical' and health['searchable_sections'] == health['searchable_documents'] == 1
    assert health['index_service_error'] == 'quota_exhausted'
    catalogue = api.client.get('/api/documents?department=production').json()
    assert catalogue['companies'] == ['Toyota'] and catalogue['documents'] == [source.document]
    assert catalogue['catalogue'][0]['status'] == 'searchable' and catalogue['catalogue'][0]['sections'] == 1
    assert catalogue['database']['chunks'] == 0
    assert api.main.store.load_snapshot(api.main.EMBEDDING_MODEL, api.main.EMBEDDING_DIM) is None
    assert api.main.store.load_sources()[0].content == source.content
    logs = capsys.readouterr().out
    assert 'quota_exhausted' in logs and 'PRIVATE-PROVIDER-BODY' not in logs


def test_lexical_cache_refreshes_visibility_and_preserves_reader_departments(api, password_hash):
    public = register(api, 'production.txt', 'Just-in-Time synchronizes production and replenishment.')
    safety = register(api, 'safety.txt', 'Safety staff inspect every machine guard before production.', 'safety', 'private')
    register(api, 'finance.txt', 'PRIVATE-FINANCE-CONTENT concerns production budgets.', 'finance', 'private')
    captures = []
    failing_embeddings(api, [])
    checked_generation(api, captures)
    assert api.client.post('/api/chat', json={'question': 'Just in time'}).json()['grounded']
    api.main.store.update_metadata(public.document, {'visibility': 'private'}, actor='offline_fixture')
    assert api.client.get('/api/documents').json()['catalogue'] == []
    assert api.client.get('/api/health').json()['searchable_sections'] == 0
    assert not api.client.post('/api/chat', json={'question': 'Just in time'}).json()['grounded']
    reader = configure_readers(api, password_hash)
    result = api.client.post('/api/chat', headers=reader, json={'question': 'machine guards', 'department': 'safety'}).json()
    assert result['grounded'] and result['retrieval_mode'] == 'lexical'
    assert {item['document'] for item in result['sources']} == {safety.document}
    assert 'PRIVATE-FINANCE-CONTENT' not in captures[-1] and 'production.txt' not in captures[-1]


def test_query_embedding_outage_uses_real_bm25_and_retains_the_stored_vectors(api):
    assert add_text(api, text='Workers must wear safety glasses when operating production machinery.').status_code == 200
    before = api.main.store.load_snapshot(api.main.EMBEDDING_MODEL, api.main.EMBEDDING_DIM)
    calls, captures = [], []
    failing_embeddings(api, calls)
    checked_generation(api, captures)
    result = api.client.post('/api/chat', headers=api.auth, json={'question': 'safety glasses'}).json()
    assert result['grounded'] and result['retrieval_mode'] == 'lexical' and result['sources'][0]['relevance'] is None
    assert calls == ['RETRIEVAL_QUERY']
    assert api.main.store.load_snapshot(api.main.EMBEDDING_MODEL, api.main.EMBEDDING_DIM) == before
    assert api.client.get('/api/health', headers=api.auth).json()['retrieval_mode'] == 'hybrid'


def test_kaizen_receives_only_real_authorized_passages_without_vectors(api):
    source = register(api, 'production.txt', 'Toyota describes Just-in-Time production and jidoka.')
    register(api, 'private.txt', 'PRIVATE-FINANCE-CONTENT describes restricted productivity data.', 'finance', 'private')
    failing_embeddings(api, [])
    captured = []
    def research(client, sources, chunks, company, question, *args, **kwargs):
        captured.append((sources, chunks))
        return _base_response(company, question)
    api.monkeypatch.setattr(api.main, 'run_kaizen', research)
    result = api.client.post('/api/kaizen', json={'question': 'Improve production', 'company': 'Toyota'}).json()
    assert result['retrieval_mode'] == 'lexical'
    assert {item['document'] for item in captured[-1][0]} == {source.document}
    assert {item['source'] for item in captured[-1][1]} == {source.document}
    assert 'PRIVATE-FINANCE-CONTENT' not in str(captured)


def test_provider_failure_recovers_basic_topic_with_literal_evidence_and_no_model_claim(api):
    text = 'Just-in-Time synchronizes production so only what is needed is made when it is needed.'
    register(api, 'production.txt', text)
    register(api, 'private.txt', 'PRIVATE-FINANCE-CONTENT explains Just-in-Time costs.', 'finance', 'private')
    failing_embeddings(api, [])
    def unavailable(*args, **kwargs):
        error = EmbeddingQuotaError('PRIVATE-GENERATION-BODY')
        error.code = 503
        raise error
    api.monkeypatch.setattr(api.main, 'generate_structured', unavailable)
    for question, history in [('Just in time', []), ('why does that help?', [{'question': 'Just in time'}])]:
        result = api.client.post('/api/chat', json={'question': question, 'history': history}).json()
        assert result['grounded'] and result['answer_method'] == 'source_excerpt'
        assert result['model_used'] is None and result['retrieval_mode'] == 'lexical'
        assert result['answer'] == 'Source excerpt:\n\n“' + text + '” [S1]'
        assert result['sources'][0]['document'] == 'production.txt'
    refused = api.client.post('/api/chat', json={'question': 'How many parts must we keep for JIT?'}).json()
    assert not refused['grounded'] and refused['answer_method'] is None


def test_bad_model_quote_is_rejected_then_discarded_from_separate_basic_excerpt_recovery(api):
    text = 'Just-in-Time synchronizes production so only what is needed is made when it is needed.'
    register(api, 'production.txt', text)
    failing_embeddings(api, [])
    poisoned = {'supported': True, 'answer': 'POISONED-GENERATED-CONTENT [S1]',
                'supports': [{'source_id': 'S1', 'quote_id': '', 'quote': 'Invented source quotation that never occurred.'}], 'missing_information': ''}
    with pytest.raises(api.main.AnswerIntegrityError) as rejected:
        api.main.validate_answer(json.dumps(poisoned), [{'text': text}])
    assert rejected.value.reason == 'quote_mismatch'
    def invalid_answer(*args, **kwargs):
        return SimpleNamespace(text=json.dumps(poisoned)), 'offline-fixture-model'
    api.monkeypatch.setattr(api.main, 'generate_structured', invalid_answer)
    result = api.client.post('/api/chat', json={'question': 'Just in time'}).json()
    assert result['grounded'] and result['answer_method'] == 'source_excerpt'
    assert result['validation_error'] is None and result['recovery_reason'] == 'quote_mismatch'
    assert result['model_used'] is None and 'POISONED-GENERATED-CONTENT' not in result['answer']
    assert result['answer'] == 'Source excerpt:\n\n“' + text + '” [S1]'


@pytest.mark.parametrize('marker,reason', [('[S999]', 'unknown_source_reference'), ('[S1, page 1]', 'malformed_source_reference')])
def test_poisoned_model_ids_remain_invalid_and_never_enter_recovered_basic_reply(api, marker, reason):
    text = 'Just-in-Time synchronizes production so only what is needed is made when it is needed.'
    register(api, 'production.txt', text)
    failing_embeddings(api, [])
    poisoned = {'supported': True, 'answer': 'POISONED-GENERATED-CONTENT ' + marker,
                'supports': [{'source_id': 'S1', 'quote': text}], 'missing_information': ''}
    with pytest.raises(api.main.AnswerIntegrityError) as rejected:
        api.main.validate_answer(json.dumps(poisoned), [{'text': text}])
    assert rejected.value.reason == reason
    api.monkeypatch.setattr(api.main, 'generate_structured', lambda *a, **k: (SimpleNamespace(text=json.dumps(poisoned)), 'offline-model'))
    result = api.client.post('/api/chat', json={'question': 'Just in time'}).json()
    assert result['grounded'] and result['answer_method'] == 'source_excerpt'
    assert result['recovery_reason'] == reason and result['validation_error'] is None
    assert result['model_used'] is None and result['answer'] == 'Source excerpt:\n\n“' + text + '” [S1]'
    assert 'POISONED-GENERATED-CONTENT' not in result['answer']


def test_unsupported_basic_definition_can_quote_real_evidence_but_site_requests_still_refuse(api):
    text = 'Just-in-Time synchronizes production so only what is needed is made when it is needed.'
    register(api, 'production.txt', text)
    failing_embeddings(api, [])
    unsupported = {'supported': False, 'answer': 'POISONED-UNSUPPORTED-TEXT', 'supports': [], 'missing_information': 'Missing information'}
    api.monkeypatch.setattr(api.main, 'generate_structured', lambda *a, **k: (SimpleNamespace(text=json.dumps(unsupported)), 'offline-model'))
    result = api.client.post('/api/chat', json={'question': 'Just in time'}).json()
    assert result['grounded'] and result['recovery_reason'] == 'insufficient_evidence'
    assert result['answer_method'] == 'source_excerpt' and result['model_used'] is None
    assert 'POISONED-UNSUPPORTED-TEXT' not in result['answer']
    for question in ['What JIT settings are required in our factory?', 'How many parts does JIT need?']:
        refused = api.client.post('/api/chat', json={'question': question}).json()
        assert not refused['grounded'] and refused['refusal_reason'] == 'insufficient_evidence'
        assert refused['answer_method'] is None and refused['recovery_reason'] is None


def test_private_only_topic_never_reaches_generation_or_excerpt_recovery(api):
    register(api, 'private.txt', 'Just-in-Time synchronizes production using PRIVATE-FINANCE-CONTENT.', 'finance', 'private')
    failing_embeddings(api, [])
    def forbidden(*args, **kwargs):
        raise AssertionError('Private-only public request must stop before generation')
    api.monkeypatch.setattr(api.main, 'generate_structured', forbidden)
    result = api.client.post('/api/chat', json={'question': 'Just in time'}).json()
    assert not result['grounded'] and result['sources'] == []
    assert result['answer_method'] is None and result['recovery_reason'] is None
    assert 'PRIVATE-FINANCE-CONTENT' not in result['answer']


def test_real_generator_invalid_client_does_not_mask_a_local_programming_error(api):
    register(api, 'production.txt', 'Just-in-Time synchronizes production so only what is needed is made when it is needed.')
    failing_embeddings(api, [])
    # Exercise the real generate_structured path: its models lookup raises
    # AttributeError and attaches a model marker despite no provider request.
    api.monkeypatch.setattr(api.main, 'client', object())
    result = api.client.post('/api/chat', json={'question': 'Just in time'}).json()
    assert not result['grounded'] and result['refusal_reason'] == 'generation_error'
    assert result['answer_method'] is None and result['service_error'] == 'provider_error'
