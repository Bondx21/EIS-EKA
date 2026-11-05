import json
import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from answering import validate_answer, answer_prompt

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
