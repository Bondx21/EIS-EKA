"""Document search stays available while optional semantic indexing is offline."""
import threading
from concurrent.futures import ThreadPoolExecutor

from test_admin import api, password_hash
from test_lexical_fallback import EmbeddingQuotaError, register


def upload(api, title, text, *, visibility='public'):
    return api.client.post('/api/admin/sources/text', headers=api.auth,
                           json={'title': title, 'text': text, 'visibility': visibility})


def test_keyless_upload_and_local_reindex_preserve_access_and_source_bytes(api):
    api.monkeypatch.setattr(api.main, 'client', None)
    text = 'The packaging team stores blue cartons in the west storeroom.'
    data = upload(api, 'Carton storage', text, visibility='private').json()
    assert data['status'] == 'searchable' and data['added_sections'] == 1 and data['indexed_sections'] == 0
    assert api.main.store.load_sources()[0].content == text.encode()
    assert upload(api, 'Duplicate carton storage', text).status_code == 409
    public = api.client.get('/api/health').json()
    assert public['retrieval_mode'] == 'unavailable' and public['searchable_sections'] == 0
    private = api.client.get('/api/health', headers=api.auth).json()
    assert private['status'] == 'ok' and private['retrieval_mode'] == 'lexical'
    assert private['embedding_status'] == 'not_configured' and private['indexed_sections'] == 0
    assert private['searchable_sections'] == private['searchable_documents'] == 1
    rebuilt = api.client.post('/api/admin/reindex', headers={'X-Admin-Key': 'test-legacy-key'}).json()
    assert rebuilt['status'] == 'searchable' and rebuilt['searchable_sections'] == 1
    assert rebuilt['indexed_sections'] == 0 and rebuilt['retrieval_mode'] == 'lexical'


def test_provider_quota_during_upload_keeps_validated_text_searchable(api):
    def quota(*args, **kwargs):
        raise EmbeddingQuotaError('fixture')

    api.monkeypatch.setattr(api.main, 'embed_texts', quota)
    response = upload(api, 'Carton storage', 'The packing line replenishes cartons from the west shelf.')
    assert response.status_code == 200 and response.json()['status'] == 'searchable'
    health = api.client.get('/api/health').json()
    assert health['indexed_sections'] == 0 and health['searchable_sections'] == 1
    assert health['status'] == 'ok' and health['index_service_error'] == 'quota_exhausted'


def test_saved_vectors_are_counted_even_if_the_key_is_later_removed(api):
    response = upload(api, 'Supplies', 'The packing office orders tape when the bin reaches its reorder mark.')
    assert response.json()['status'] == 'indexed'
    api.monkeypatch.setattr(api.main, 'client', None)
    health = api.client.get('/api/health').json()
    assert health['status'] == 'ok' and health['embedding_status'] == 'ready'
    assert health['indexed_sections'] == health['searchable_sections'] == 1
    assert health['retrieval_mode'] == 'lexical'
    rows, vectors = api.main.retrieval_snapshot(False)
    assert rows[0]['source'] == response.json()['document'] and vectors is None


def test_readers_and_uploads_work_during_embedding_and_late_sources_are_indexed(api):
    register(api, 'first.txt', 'The packing department orders tape from local suppliers.')
    entered, release = threading.Event(), threading.Event()
    embed = api.main.embed_texts
    calls = []

    def delayed(texts, task_type):
        calls.append(len(texts))
        entered.set()
        assert release.wait(6)
        return embed(texts, task_type)

    api.monkeypatch.setattr(api.main, 'embed_texts', delayed)
    with ThreadPoolExecutor(1) as pool:
        try:
            pool.submit(api.main.startup).result(timeout=3)
            assert entered.wait(3)
            health = pool.submit(api.client.get, '/api/health').result(timeout=2).json()
            assert health['status'] == 'ok' and health['retrieval_mode'] == 'lexical'
            rows, matrix = pool.submit(api.main.retrieval_snapshot, False).result(timeout=2)
            assert {row['source'] for row in rows} == {'first.txt'} and matrix is None
            result = pool.submit(upload, api, 'Late source', 'The packing office records all tape deliveries.').result(timeout=2)
            assert result.status_code == 200 and result.json()['status'] == 'searchable'
        finally:
            release.set()
            assert api.main.BACKGROUND_INDEX.acquire(timeout=6)
            api.main.BACKGROUND_INDEX.release()
    assert calls == [1, 2]
    after = api.client.get('/api/health').json()
    assert after['embedding_status'] == 'ready' and after['retrieval_mode'] == 'hybrid'
    assert after['searchable_sections'] == after['indexed_sections'] == 2
