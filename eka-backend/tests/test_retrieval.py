import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retrieval import split_passages, bm25, hybrid_rank, lexical_rank, question_context


def test_passages_keep_complete_words_and_paragraphs():
    text = 'First procedure: inspect guards before starting.\n\nSecond procedure: document the inspection result.'
    assert split_passages(text) == ['First procedure: inspect guards before starting. Second procedure: document the inspection result.']
    words = ['component' + str(index) for index in range(400)]
    passages = split_passages(' '.join(words), size=200, overlap=30)
    assert max(map(len, passages)) <= 200
    assert set(words).issubset(set(' '.join(passages).split()))


def test_title_terms_apply_to_body_passages():
    chunks = [
        {'title': 'Supplier sustainability guidance', 'text': 'Provide safe and healthy working environments.'},
        {'title': 'Procurement overview', 'text': 'Supplier sustainability guidance is available separately.'},
    ]
    assert bm25('supplier sustainability safe healthy working', chunks)[0] > bm25('supplier sustainability safe healthy working', chunks)[1]


def test_lexical_hit_survives_low_semantic_score():
    chunks = [{'text': 'Jidoka detects process abnormalities.', 'company': 'Toyota'}, {'text': 'Employee catering is available.', 'company': 'Toyota'}]
    hits = hybrid_rank('What is jidoka?', chunks, [.2, .1])
    assert hits[0]['chunk'] == chunks[0]
    assert len(hits) == 1


def test_company_scope_never_leaks_other_company_passages():
    chunks = [{'text': 'Safety procedure.', 'company': 'Toyota'}, {'text': 'Safety procedure for Ford.', 'company': 'Ford'}]
    assert all(hit['chunk']['company'] == 'Toyota' for hit in hybrid_rank('Safety', chunks, [.5, .99], company='Toyota'))
    assert hybrid_rank('Safety', chunks, [.5, .99], company='Unknown') == []


def test_nonfinite_and_duplicate_results_are_excluded():
    chunks = [{'text': 'A supplier safety rule.'}, {'text': 'A supplier safety rule.'}, {'text': 'Different safety rule.'}]
    hits = hybrid_rank('Safety rule', chunks, [.8, .9, float('nan')])
    assert len(hits) == 1


def test_natural_production_fragments_keep_the_topic_and_department_scope():
    chunks = [
        {'text': 'Just-in-Time synchronizes production and replenishment.', 'company': 'Toyota', 'department_ids': ['production']},
        {'text': 'Just-in-Time is discussed in a restricted finance note.', 'company': 'Toyota', 'department_ids': ['finance']},
        {'text': 'Just-in-Time is discussed by another company.', 'company': 'Ford', 'department_ids': ['production']},
    ]
    for fragment in ['Just in time', 'just–in–time', 'produce only when needed', 'make only what is needed']:
        query, _ = question_context(fragment)
        assert 'Just-in-Time'.casefold() in query.casefold()
        hits = hybrid_rank(query, chunks, [.1, .99, .99], company='Toyota', department='production')
        assert [item['chunk'] for item in hits] == chunks[:1]


def test_short_followups_inherit_a_topic_but_explicit_new_topics_do_not():
    previous = [{'question': 'What is JIT production?', 'answer': 'PRIVATE-INVENTED-ANSWER'}]
    for followup in ['Benefits?', 'Examples?', 'Why?']:
        query, history = question_context(followup, previous)
        assert 'Just-in-Time' in query and 'PRIVATE-' not in query
        assert history == ['What is JIT production?']
    for standalone in ['Safety', 'JIT', 'produce only when needed']:
        query, _ = question_context(standalone, previous)
        assert 'Prior question topic' not in query


def test_lexical_ranking_uses_actual_terms_and_preserves_scope_without_semantic_scores():
    chunks = [{'text': 'Jidoka detects abnormalities.', 'company': 'Toyota', 'department_ids': ['production']},
              {'text': 'Jidoka is described in private finance material.', 'company': 'Toyota', 'department_ids': ['finance']},
              {'text': 'Jidoka jidoka jidoka.', 'company': 'Ford', 'department_ids': ['production']}]
    for question in ['stop the machine when something goes wrong', 'the machine automatically stops after a fault']:
        query, _ = question_context(question)
        assert 'jidoka' in query
        hits = lexical_rank(query, chunks, company='Toyota', department='production')
        assert [item['chunk'] for item in hits] == chunks[:1]
        assert hits[0]['semantic_score'] is None and hits[0]['lexical_score'] > 0
    assert lexical_rank('unmentioned topic', chunks) == []
