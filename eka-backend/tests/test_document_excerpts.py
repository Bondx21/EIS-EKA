"""Local answer recovery selects literal evidence from the permitted hits."""
import json
from pathlib import Path

import pytest

from answering import related_source_excerpts, source_excerpt_answer
from retrieval import lexical_rank, split_passages


@pytest.fixture
def toyota_briefs():
    pack = Path(__file__).resolve().parents[2] / 'eka-company-sources'
    manifest = json.loads((pack / 'manifest.json').read_text(encoding='utf-8'))
    passages = []
    for source in manifest['sources']:
        path = pack / source['file']
        if path.suffix == '.txt':
            for text in split_passages(path.read_text(encoding='utf-8')):
                passages.append({'text': text, 'company': source['company'], 'title': source['title']})
    return passages


@pytest.mark.parametrize('question,expected', [
    ('What are the two pillars of the Toyota Production System?', 'Its two pillars are jidoka and Just-in-Time.'),
    ('What does Toyota Motor Corporation mean by jidoka?', 'Jidoka adds human judgement to automation.'),
    ('What does Toyota mean by jidoka?', 'Equipment can stop when an abnormality occurs'),
    ("What does an andon display do in Toyota's production system?", 'The andon display signals the problem.'),
    ('Does Toyota Just-in-Time mean holding zero inventory?', 'It does not mean keeping zero inventory.'),
    ('In which year did Toyota issue its health commitment?', 'Its health commitment was issued in 2017.'),
    ("In Toyota's TPS, what happens when an abnormality is detected?", 'Equipment can stop when an abnormality occurs'),
])
def test_real_library_questions_recover_literal_source_text(toyota_briefs, question, expected):
    hits = [result['chunk'] for result in lexical_rank(question, toyota_briefs)]
    result = source_excerpt_answer(question, hits)
    assert result['supported'] and expected in result['answer']
    assert '[S1]' in result['answer'] and expected in hits[0]['text']


def test_a_new_document_and_a_new_topic_are_eligible_without_an_allowlist():
    quote = 'Damaged packaging is reported to the receiving desk before unloading.'
    passages = [{'text': 'The stockroom keeps a register of all incoming items.'}, {'text': quote}]
    result = source_excerpt_answer('How is damaged packaging reported?', passages)
    assert result['answer'] == 'Source excerpt:\n\n“' + quote + '” [S2]'
    result = source_excerpt_answer('Where do we report damaged packaging?', passages)
    assert result['answer'].endswith('” [S2]')


def test_a_related_sentence_cannot_establish_an_unmentioned_penalty():
    quote = 'Damaged packaging is reported to the receiving desk before unloading.'
    passages = [{'text': quote}]
    question = 'What penalty applies to damaged packaging?'
    assert source_excerpt_answer(question, passages) is None
    assert related_source_excerpts(question, passages) == [{'source_id': 'S1', 'quote': quote}]


@pytest.mark.parametrize('question', [
    'What is my salary at the plant?',
    'Which emergency settings must our factory use?',
    'Did the packaging delay last 5 days?',
    'How many shipping cartons did we discard last month?',
    'Why does that help?',
    'What does Rival Company mean by jidoka?',
])
def test_no_false_grounding_for_site_or_company_specific_details(question):
    passages = [{'text': 'The packaging delay was recorded as 50 days. Jidoka adds human judgement to automation.',
                 'title': 'Production guidance', 'company': 'Toyota Motor Corporation'}]
    assert source_excerpt_answer(question, passages) is None


def test_returned_quotes_cannot_cite_material_outside_the_selected_sources():
    passages = [{'text': 'Published packaging procedures are defined in the reference [S9].'}]
    assert source_excerpt_answer('What are the published packaging procedures?', passages) is None
    assert related_source_excerpts('What are the published packaging procedures?', passages) == []


def test_a_list_heading_does_not_establish_the_items_and_a_title_cannot_change_the_subject():
    mention = [{'text': 'This agenda mentions two pillars of the Toyota Production System.',
                'title': 'Toyota Production System', 'company': 'Toyota Motor Corporation'}]
    assert source_excerpt_answer('What are the two pillars of the Toyota Production System?', mention) is None
    different_metal = [{'text': 'Tungsten nuts are discarded after inspection.', 'title': 'Copper'}]
    assert source_excerpt_answer('How are copper nuts discarded?', different_metal) is None
    different_event = [{'text': 'An abnormality is logged when a power interruption occurs.'}]
    assert source_excerpt_answer('What happens when an abnormality is detected?', different_event) is None
