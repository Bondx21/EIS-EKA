import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retrieval import split_passages, bm25, hybrid_rank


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
