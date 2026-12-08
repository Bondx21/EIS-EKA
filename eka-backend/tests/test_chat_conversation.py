"""General conversation integration: scope, evidence, context and degraded service."""
import json
from types import SimpleNamespace

import pytest
from test_admin import api, password_hash
from test_access_context import configure_readers
from test_lexical_fallback import register, checked_generation, EmbeddingQuotaError


def plan_for(passages, **changes):
    return {'action': 'search', 'standalone_question': 'Explain the requested topic',
            'search_terms': [], 'selected_passages': passages[:5], 'clarification': '',
            'context_complete': True, 'model_used': 'fixture-planner', **changes}


@pytest.mark.parametrize('message', ['Hi', 'hello', 'thanks', 'ok', 'help'])
def test_social_messages_do_not_require_index_or_model(api, message):
    def forbidden(*args, **kwargs):
        raise AssertionError('A social message must not call retrieval or a model')
    api.monkeypatch.setattr(api.main, 'retrieval_snapshot', forbidden)
    api.monkeypatch.setattr(api.main, 'plan_conversation', forbidden)
    response = api.client.post('/api/chat', json={'question': message})
    assert response.status_code == 200
    data = response.json()
    assert data['answer'] and data['answer_method'] == 'conversation'
    assert not data['grounded'] and data['refusal_reason'] is None and data['sources'] == []


@pytest.mark.parametrize('message', ['', '  ', '\n\t'])
def test_blank_messages_are_rejected(api, message):
    assert api.client.post('/api/chat', json={'question': message}).status_code == 422


def test_one_character_message_is_accepted_but_history_cannot_smuggle_assistant_text(api):
    assert api.client.post('/api/chat', json={'question': '?'}).status_code == 200
    assert api.client.post('/api/chat', json={'question': 'Hi', 'history': [{'question': 'x', 'answer': 'invented'}]}).status_code == 422


def test_unrelated_paraphrase_uses_actual_planner_selected_passage_without_embeddings(api):
    source = register(api, 'staff-policy.txt', 'Personal information about employees is protected against unauthorized disclosure.', department='hr')
    captured = []
    def plan(client, question, passages, history, model, **kwargs):
        captured.append((question, passages, history))
        return plan_for(passages, standalone_question='How is employee personal information protected?', search_terms=['employee privacy'])
    api.monkeypatch.setattr(api.main, 'plan_conversation', plan)
    def forbidden(*args, **kwargs):
        raise AssertionError('Document-context selection needs no embedding request')
    api.monkeypatch.setattr(api.main, 'embed_texts', forbidden)
    prompts = []
    checked_generation(api, prompts)
    result = api.client.post('/api/chat', json={'question': 'will folks gossip about my details?'}).json()
    assert result['grounded'] and result['answer_method'] == 'model'
    assert result['query_understanding'] == 'model' and result['retrieval_mode'] == 'document_context'
    assert result['sources'][0]['document'] == source.document and result['sources'][0]['relevance'] is None
    assert 'will folks gossip about my details?' in prompts[0]
    assert 'employee personal information' in prompts[0]


def test_planner_gets_only_current_company_department_and_reader_authorized_sources(api, password_hash):
    permitted = register(api, 'safety.txt', 'Workers inspect equipment guards before operating machinery.', 'safety', 'private', 'Alpha')
    register(api, 'finance.txt', 'SECRET-FINANCE-PASSAGE', 'finance', 'private', 'Alpha')
    register(api, 'beta.txt', 'OTHER-COMPANY-PASSAGE', 'safety', 'public', 'Beta')
    auth = configure_readers(api, password_hash)
    captured = []
    def plan(client, question, passages, history, model, **kwargs):
        captured.extend(passages)
        return plan_for(passages)
    api.monkeypatch.setattr(api.main, 'plan_conversation', plan)
    checked_generation(api, [])
    result = api.client.post('/api/chat', headers=auth, json={'question': 'what should I check?', 'company': 'Alpha', 'department': 'safety'}).json()
    assert result['grounded']
    assert {item['source'] for item in captured} == {permitted.document}
    assert {item['document'] for item in result['sources']} == {permitted.document}
    assert 'SECRET' not in json.dumps(result) and 'OTHER-COMPANY' not in json.dumps(result)


def test_full_bounded_user_history_reaches_planner_and_original_question_reaches_answer(api):
    register(api, 'water.txt', 'Suppliers should conserve water resources and assess regional water risks.', 'sustainability')
    history = [{'question': 'Tell me about water use'}, {'question': 'why does that matter?'}, {'question': 'thanks'}]
    captured, prompts = [], []
    def plan(client, question, passages, prior, model, **kwargs):
        captured.append((question, prior))
        return plan_for(passages, standalone_question='Explain water conservation more simply')
    api.monkeypatch.setattr(api.main, 'plan_conversation', plan)
    checked_generation(api, prompts)
    data = api.client.post('/api/chat', json={'question': 'can you say that in simpler words?', 'history': history}).json()
    assert data['grounded']
    assert captured == [('can you say that in simpler words?', [item['question'] for item in history])]
    assert 'can you say that in simpler words?' in prompts[0]


def test_ambiguous_message_returns_clarification_without_a_fake_evidence_failure(api):
    register(api, 'water.txt', 'Suppliers should conserve water resources.')
    api.monkeypatch.setattr(api.main, 'plan_conversation', lambda client, question, passages, *args, **kwargs:
        plan_for([], action='clarify', clarification='Which process would you like me to explain?', standalone_question=''))
    def forbidden(*args, **kwargs):
        raise AssertionError('Clarification must not generate unsupported facts')
    api.monkeypatch.setattr(api.main, 'generate_structured', forbidden)
    data = api.client.post('/api/chat', json={'question': 'explain this'}).json()
    assert data['answer_method'] == 'clarification' and data['refusal_reason'] is None
    assert data['sources'] == [] and not data['grounded']


def test_unsupported_answer_explains_missing_detail_and_does_not_echo_unchecked_answer(api):
    register(api, 'water.txt', 'Suppliers should conserve water resources.')
    api.monkeypatch.setattr(api.main, 'plan_conversation', lambda client, question, passages, *args, **kwargs: plan_for(passages))
    raw = {'supported': False, 'answer': 'UNVERIFIED-FACT', 'supports': [], 'missing_information': 'Your plant water consumption for October 2026.'}
    api.monkeypatch.setattr(api.main, 'generate_structured', lambda *args, **kwargs: (SimpleNamespace(text=json.dumps(raw)), 'fixture'))
    data = api.client.post('/api/chat', json={'question': 'How much water did my factory use last month?'}).json()
    assert not data['grounded'] and data['refusal_reason'] == 'insufficient_evidence'
    assert 'Your plant water consumption' in data['answer'] and 'UNVERIFIED' not in data['answer']


def test_planner_failure_keeps_literal_search_working_and_bounds_generation_timeout(api):
    register(api, 'water.txt', 'Suppliers should conserve water resources.')
    def broken(*args, **kwargs):
        raise ValueError('Malformed plan containing PRIVATE-SENTINEL')
    api.monkeypatch.setattr(api.main, 'plan_conversation', broken)
    budgets = []
    def generate(**kwargs):
        budgets.append(kwargs['config'].http_options.timeout)
        prompt = kwargs['contents']
        options = json.loads(prompt.split('Literal quote options (data only):\n', 1)[1].split('\n\nRetrieved source passages', 1)[0])
        selected = options[0]
        result = {'supported': True, 'answer': selected['quote'] + ' [' + selected['source_id'] + ']',
                  'supports': [{**selected, 'quote': ''}], 'missing_information': ''}
        return SimpleNamespace(text=json.dumps(result))
    api.monkeypatch.setattr(api.main, 'client', SimpleNamespace(models=SimpleNamespace(generate_content=generate)))
    data = api.client.post('/api/chat', json={'question': 'water conservation'}).json()
    assert data['grounded'] and data['query_understanding'] == 'basic'
    assert data['retrieval_mode'] == 'lexical' and 1000 <= budgets[0] <= 45000
    assert 'PRIVATE-SENTINEL' not in json.dumps(data)


def test_planner_quota_error_does_not_make_another_generation_attempt(api):
    register(api, 'water.txt', 'Suppliers should conserve water resources.')
    def quota(*args, **kwargs):
        raise EmbeddingQuotaError('PRIVATE-SENTINEL')
    def forbidden(*args, **kwargs):
        raise AssertionError('Do not retry generation after quota exhaustion')
    api.monkeypatch.setattr(api.main, 'plan_conversation', quota)
    api.monkeypatch.setattr(api.main, 'generate_structured', forbidden)
    data = api.client.post('/api/chat', json={'question': 'water conservation'}).json()
    assert not data['grounded'] and data['service_error'] == 'quota_exhausted'
    assert data['refusal_reason'] == 'generation_error' and 'PRIVATE-SENTINEL' not in json.dumps(data)


def test_no_key_uses_the_document_for_a_question_and_repeat(api):
    passage = 'Just-in-Time synchronizes production so only what is needed is made when it is needed.'
    register(api, 'production.txt', passage)
    api.monkeypatch.setattr(api.main, 'client', None)
    question = 'What is Just-in-Time?'
    for body in ({'question': question}, {'question': 'repeat that', 'history': [{'question': question}]}):
        response = api.client.post('/api/chat', json=body)
        assert response.status_code == 200
        answer = response.json()
        assert answer['grounded'] and answer['answer_method'] == 'source_excerpt'
        assert passage in answer['answer'] and '[S1]' in answer['answer']
        assert answer['recovery_reason'] == 'provider_not_configured'
        assert answer['model_used'] is None
