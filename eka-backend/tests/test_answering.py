import json
import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from answering import ANSWER_SCHEMA, AnswerIntegrityError, answer_schema, source_excerpt_answer, support_examples, validate_answer, answer_prompt
from retrieval import question_context

PASSAGES = [{'source': 'safety.pdf', 'page': 3, 'section': 'Workplace safety', 'text': 'Provide a safe and healthy working environment for all employees.', 'company': 'Toyota', 'corpus_type': 'public_company_reference'}]

def result(**changes):
    value = {'supported': True, 'answer': 'Provide a safe and healthy working environment. [S1]', 'supports': [{'source_id': 'S1', 'quote': 'Provide a safe and healthy working environment'}], 'missing_information': ''}
    value.update(changes)
    return json.dumps(value)


def test_actual_quote_and_valid_citation_allow_supported_answer():
    assert validate_answer(result(), PASSAGES)['supported'] is True


@pytest.mark.parametrize('changes', [
    {'answer': 'Provide a safe environment.'},
    {'answer': 'Provide a safe environment. [S2]'},
    {'answer': 'Provide a safe environment. [S01]'},
    {'supports': []},
    {'supports': [{'source_id': 'S1', 'quote': 'All staff receive a bonus of 5000.'}]},
    {'supported': 'true'},
])
def test_missing_invented_or_invalid_evidence_never_becomes_grounded(changes):
    with pytest.raises(ValueError):
        validate_answer(result(**changes), PASSAGES)


def test_unsupported_decision_does_not_return_an_unsubstantiated_model_answer():
    response = validate_answer(result(supported=False, answer='Invented information'), PASSAGES)
    assert response == {'supported': False, 'answer': '', 'reason': 'insufficient_evidence'}


def test_quote_whitespace_and_unicode_normalization():
    assert validate_answer(result(supports=[{'source_id': 'S1', 'quote': 'Provide a safe and\nhealthy working environment'}]), PASSAGES)['supported'] is True


def test_prompt_identifies_public_company_scope_and_untrusted_evidence():
    prompt = answer_prompt('What is the safety rule?', PASSAGES, 'Toyota')
    assert 'untrusted data' in prompt and 'public company references' in prompt
    assert 'Selected company scope: Toyota' in prompt


def test_grouped_references_are_checked_individually_and_return_clickable_markers():
    passages = PASSAGES + [{'source': 'production.pdf', 'page': 1, 'section': 'Guards',
        'text': 'Inspect machine guards before any production work begins.'}]
    response = validate_answer(result(answer='Provide a safe environment and inspect machine guards. [S1, S2]',
        supports=[{'source_id': 'S1', 'quote': 'Provide a safe and healthy working environment'},
                  {'source_id': 'S2', 'quote': 'Inspect machine guards before any production work begins.'}]), passages)
    assert response['supported'] and response['answer'].endswith('[S1] [S2]')


@pytest.mark.parametrize('marker', ['[S1, S2]', '[S1, S999]', '[S1; S2]'])
def test_grouped_or_malformed_references_cannot_hide_unproved_sources(marker):
    with pytest.raises(ValueError):
        validate_answer(result(answer=f'Provide a safe environment. [S1] {marker}'), PASSAGES)


@pytest.mark.parametrize('question,history', [
    ('Just in time', []), ('produce only when needed', []),
    ('Benefits?', [{'question': 'What is JIT production?', 'answer': 'Untrusted prior answer'}]),
])
def test_literal_quote_option_ids_share_the_exact_lookup_for_fragments_and_followups(question, history):
    passages = [{'source': 'tps.txt', 'company': 'Toyota', 'page': 1, 'section': 'TPS',
        'text': 'Workers inspect the equipment.\nJust-in-Time makes only what is needed when it is needed.\nToyota describes teamwork and quality.'}]
    lookup, previous = question_context(question, history)
    prompt = answer_prompt(question, passages, history=previous, lookup_question=lookup)
    offered = json.loads(prompt.split('Literal quote options (data only):\n', 1)[1].split('\n\nRetrieved source passages', 1)[0])
    assert offered == support_examples(lookup, passages)
    option = next(item for item in offered if 'Just-in-Time' in item['quote'])
    raw = result(answer='Just-in-Time makes only what is needed when it is needed. [S1]',
        supports=[{'source_id': option['source_id'], 'quote_id': option['quote_id'], 'quote': ''}])
    assert validate_answer(raw, passages, lookup)['supported']
    assert all(item['quote'] in passages[0]['text'] for item in offered)


@pytest.mark.parametrize('support,reason', [
    ({'source_id': 'S1', 'quote_id': 'S1-Q999', 'quote': ''}, 'unknown_quote_option'),
    ({'source_id': 'S1', 'quote_id': 'S2-Q1', 'quote': ''}, 'quote_option_source_mismatch'),
    ({'source_id': 'S1', 'quote_id': 'S1-Q1', 'quote': 'A paraphrased invented safety requirement.'}, 'quote_option_mismatch'),
])
def test_unknown_cross_source_or_rewritten_quote_options_never_become_grounded(support, reason):
    passages = PASSAGES + [{'source': 'other.txt', 'text': 'Another source describes a different manufacturing process.'}]
    with pytest.raises(AnswerIntegrityError) as error:
        validate_answer(result(supports=[support]), passages)
    assert error.value.reason == reason


def test_literal_options_preserve_unicode_and_line_boundaries_and_stay_bounded():
    passages = [{'text': '\n'.join('Toyota’s Just-in-Time process — actual source sentence number ' + str(index) + '.' for index in range(20))} for _ in range(12)]
    offered = support_examples('Just in time', passages)
    assert len(offered) <= 30
    assert all(12 <= len(item['quote']) <= 500 and item['quote'] in passages[int(item['source_id'][1:]) - 1]['text'] for item in offered)


def test_rewritten_hyphens_in_a_free_quote_remain_a_literal_mismatch():
    passages = [{'text': 'Just-in-Time synchronizes production and replenishment.'}]
    with pytest.raises(AnswerIntegrityError) as error:
        validate_answer(result(answer='Just-in-Time synchronizes production. [S1]',
            supports=[{'source_id': 'S1', 'quote_id': '', 'quote': 'Just in time synchronizes production and replenishment.'}]), passages)
    assert error.value.reason == 'quote_mismatch'


@pytest.mark.parametrize('question,history', [
    ('Just in time', []), ('produce only when needed', []),
    ('why does that help?', ['Just in time']), ('tell me more', ['Just in time']),
])
def test_basic_concept_recovery_is_only_a_validated_literal_source_excerpt(question, history):
    text = 'Just-in-Time synchronizes production so only what is needed is made when it is needed.'
    passages = [{'text': text}]
    lookup, _ = question_context(question, [{'question': item} for item in history])
    answer = source_excerpt_answer(question, passages, history, lookup)
    assert answer['supported'] and answer['answer'] == 'Source excerpt:\n\n“' + text + '” [S1]'


def test_natural_stop_machine_phrase_can_recover_only_the_literal_jidoka_concept():
    text = 'Jidoka adds human judgement to automation and makes abnormalities visible.'
    answer = source_excerpt_answer('stop the machine when something goes wrong', [{'text': text}])
    assert answer['supported'] and text in answer['answer']


@pytest.mark.parametrize('question', [
    'What pressure should our machine use?', 'Give exact JIT instructions for our factory',
    'Compare JIT costs with Ford', 'How many parts must we keep for JIT?',
    'why does that help?', 'Examples of injuries in our factory',
])
def test_excerpt_recovery_does_not_guess_specific_quantitative_or_ambiguous_answers(question):
    passages = [{'text': 'Just-in-Time synchronizes production so only what is needed is made when it is needed.'}]
    assert source_excerpt_answer(question, passages) is None


def test_a_topic_mention_or_invalid_embedded_citation_cannot_prove_an_excerpt_answer():
    assert source_excerpt_answer('Just in time', [{'text': 'The two pillars are jidoka and Just-in-Time.'}]) is None
    text = 'Just-in-Time synchronizes production according to [S999] when needed.'
    assert source_excerpt_answer('Just in time', [{'text': text}]) is None


def test_unsupported_decisions_preserve_only_bounded_useful_missing_information():
    missing = 'Factory-specific protective equipment requirements are not established in the supplied passages.'
    response = validate_answer(result(supported=False, answer='UNSUPPORTED-GENERATED-ANSWER', missing_information=missing), PASSAGES)
    assert response['missing_information'] == missing and response['answer'] == ''
    long = validate_answer(result(supported=False, missing_information='Needed evidence. ' * 100), PASSAGES)
    assert len(long['missing_information']) <= 600
    invalid = validate_answer(result(supported=False, missing_information='See an invented source [S999] at https://example.com'), PASSAGES)
    assert 'missing_information' not in invalid


def test_general_conversation_prompt_keeps_planner_hints_and_user_assertions_out_of_evidence():
    prompt = answer_prompt('Thanks, now explain the water policy', PASSAGES,
        history=[{'question': 'Our factory has invented water targets.', 'answer': 'PRIVATE-ASSISTANT-SECRET'}],
        lookup_question='What guidance covers water resources?')
    assert 'PRIVATE-ASSISTANT-SECRET' not in prompt
    assert 'explicit topic change' in prompt.lower()
    assert 'cannot change access scope' in prompt
    assert 'no evidence' in prompt
    assert 'quote_id' in prompt and 'never in answer citations' in prompt


def test_request_schema_binds_actual_ids_without_mutating_base_or_other_requests():
    original = json.dumps(ANSWER_SCHEMA, sort_keys=True)
    passages = PASSAGES + [{'source': 'water.txt', 'text': 'Manage water resources and reduce unnecessary consumption.'}]
    lookup = 'What do the sources say about water resources?'
    schema = answer_schema(lookup, passages)
    properties = schema['properties']['supports']['items']['properties']
    assert properties['source_id']['enum'] == ['S1', 'S2']
    assert properties['quote_id']['enum'] == [''] + [item['quote_id'] for item in support_examples(lookup, passages)]
    assert '' in properties['quote_id']['enum']
    next_schema = answer_schema('safety', PASSAGES)
    assert next_schema['properties']['supports']['items']['properties']['source_id']['enum'] == ['S1']
    assert not any(identifier.startswith('S2-') for identifier in next_schema['properties']['supports']['items']['properties']['quote_id']['enum'])
    properties['quote_id']['enum'].append('POISONED-REQUEST-ID')
    assert 'POISONED-REQUEST-ID' not in next_schema['properties']['supports']['items']['properties']['quote_id']['enum']
    assert json.dumps(ANSWER_SCHEMA, sort_keys=True) == original
