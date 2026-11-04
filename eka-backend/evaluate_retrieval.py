"""Reproducible retrieval-only benchmark on the included official source pack."""
import argparse
import json
from pathlib import Path
from pypdf import PdfReader
from retrieval import bm25, normalise, split_passages


def evaluate(pack):
    pack = Path(pack).resolve()
    manifest = json.loads((pack / 'manifest.json').read_text(encoding='utf-8'))
    benchmark = json.loads((pack / 'benchmarks.json').read_text(encoding='utf-8'))
    chunks = []
    for source in manifest['sources']:
        path = (pack / source['file']).resolve()
        if not path.is_relative_to(pack):
            raise ValueError('Invalid manifest path')
        if path.suffix == '.pdf':
            reader = PdfReader(path)
            if reader.is_encrypted and not reader.decrypt(''):
                raise ValueError('PDF requires a password')
            pages = [page.extract_text() or '' for page in reader.pages]
        else:
            pages = [path.read_text(encoding='utf-8')]
        for page, text in enumerate(pages, 1):
            chunks.extend({'text': passage, 'source': source['document'], 'title': source['title'], 'page': page} for passage in split_passages(text))
    results = []
    for case in benchmark['cases']:
        if not case['expected_grounded']:
            continue
        scores = bm25(case['question'], chunks)
        ranked = sorted(range(len(chunks)), key=lambda index: (-scores[index], index))[:5]
        hits = [chunks[index] for index in ranked]
        expected = any(item['source'] in case['expected_documents'] and item['page'] in case['expected_pages'] for item in hits)
        text = normalise(' '.join(item['text'] for item in hits)).casefold()
        missing = [term for term in case['evidence_terms'] if normalise(term).casefold() not in text]
        results.append({'id': case['id'], 'expected_page_at_5': expected, 'missing_terms_at_5': missing})
    return {'method': 'BM25 with per-passage titles; no model or semantic embeddings', 'passages': len(chunks),
        'answerable_cases': len(results), 'expected_page_at_5': sum(item['expected_page_at_5'] for item in results),
        'complete_evidence_at_5': sum(not item['missing_terms_at_5'] for item in results), 'results': results,
        'limitations': 'Retrieval recall is not Gemini answer accuracy. Four unanswerable cases require evidence refusal and are not counted as retrieval successes.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--sources', default=str(Path(__file__).resolve().parent.parent / 'eka-company-sources'))
    parser.add_argument('--output')
    args = parser.parse_args()
    report = evaluate(args.sources)
    if args.output:
        Path(args.output).write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))
