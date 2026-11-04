"""Load attributed source bytes into SQLite. Embeddings are built by the API."""
import argparse
import hashlib
import json
from pathlib import Path
from knowledge_store import KnowledgeStore, SourceRecord, DuplicateSourceError


def seed(database, manifest_path):
    manifest_path = Path(manifest_path).resolve()
    manifest = json.loads(manifest_path.read_text(encoding='utf-8-sig'))
    if manifest.get('schema_version') != 1:
        raise ValueError('Unsupported source manifest')
    store = KnowledgeStore(database)
    for source in manifest['sources']:
        path = (manifest_path.parent / source['file']).resolve()
        if not path.is_relative_to(manifest_path.parent) or path.stat().st_size > 10 * 1024 * 1024:
            raise ValueError('Invalid source file')
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != source['sha256']:
            raise ValueError('Source checksum differs from manifest')
        record = SourceRecord(document=source['document'], content=content, media_type=source['media_type'],
            title=source['title'], company=source['company'], source_url=source['source_url'],
            published_at=source.get('published_at'), retrieved_at=manifest.get('retrieved_at'),
            corpus_type='public_company_reference')
        try:
            store.store_source_unindexed(record, actor='starter_import')
        except DuplicateSourceError:
            pass
    return {'database': str(store.path), **store.counts(), 'index_status': 'requires Gemini embeddings' if any(item['status'] == 'pending' for item in store.catalogue()) else 'indexed'}


if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser()
    parser.add_argument('--database', default=str(root / 'data' / 'eka.sqlite3'))
    parser.add_argument('--manifest', default=str(root.parent / 'eka-company-sources' / 'manifest.json'))
    args = parser.parse_args()
    print(json.dumps(seed(args.database, args.manifest), indent=2))
