"""Pure-standard-library durability tests; no Gemini or live credentials."""
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from knowledge_store import DuplicateSourceError, IndexConfigurationError, KnowledgeStore, SourceRecord


MODEL = "test-embedding-model"
DIM = 3


def source(document="Safety.txt", content=b"Inspect safety guards before starting machinery."):
    return SourceRecord(document=document, content=content, title="Safety procedure", company="Example Manufacturing", source_url="https://manufacturer.example.org/safety", published_at="2025-01-01", corpus_type="public_company_reference")


def chunks(document="Safety.txt"):
    return [{"source": document, "text": "Inspect safety guards before starting machinery.", "page": 1, "section": "Safety", "department": "general"}]


class KnowledgeStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / "knowledge.sqlite3"
        self.store = KnowledgeStore(self.path)

    def tearDown(self):
        self.temporary.cleanup()

    def add(self):
        return self.store.append_source(source(), chunks(), [[2, 0, 0]], MODEL, DIM, "test-admin")

    def test_source_bytes_metadata_vectors_survive_restart(self):
        self.assertEqual(self.add(), {"documents": 1, "indexed_sections": 1})
        restarted = KnowledgeStore(self.path)
        self.assertEqual(restarted.load_sources()[0].content, source().content)
        stored_chunks, vectors = restarted.load_snapshot(MODEL, DIM)
        self.assertEqual(vectors, [[1.0, 0.0, 0.0]])
        self.assertEqual(stored_chunks[0]["company"], "Example Manufacturing")
        self.assertEqual(stored_chunks[0]["source_url"], source().source_url)
        catalogue = restarted.catalogue()[0]
        self.assertEqual(catalogue["status"], "indexed")
        self.assertEqual(catalogue["sections"], 1)
        self.assertEqual(catalogue["bytes"], len(source().content))

    def test_source_content_duplicate_rejected_under_different_name_and_type(self):
        self.add()
        with self.assertRaises(DuplicateSourceError):
            self.store.append_source(SourceRecord(document="Duplicate.pdf", content=source().content, media_type="application/pdf"), chunks("Duplicate.pdf"), [[1, 0, 0]], MODEL, DIM)
        self.assertEqual(self.store.counts()["documents"], 1)

    def test_vector_revision_invalidated_and_rebuilt(self):
        self.add()
        self.assertIsNone(self.store.load_snapshot("another-model", DIM))
        self.assertIsNone(self.store.load_snapshot(MODEL, 4))
        with self.assertRaises(IndexConfigurationError):
            self.store.append_source(source("Second.txt", b"A distinct second source."), chunks("Second.txt"), [[0, 1, 0]], "another-model", DIM)
        self.store.replace_index(chunks(), [[0, 1, 0]], "another-model", DIM)
        self.assertEqual(self.store.load_snapshot("another-model", DIM)[1], [[0.0, 1.0, 0.0]])
        self.assertEqual(self.store.load_sources()[0].content, source().content)

    def test_bad_embedding_cannot_install_source(self):
        self.add()
        before = self.store.load_snapshot(MODEL, DIM)
        for vector in ([[1, 0]], [[float("nan"), 0, 0]], [[0, 0, 0]], []):
            with self.subTest(vector=vector), self.assertRaises(ValueError):
                self.store.append_source(source("Second.txt", b"Distinct source bytes."), chunks("Second.txt"), vector, MODEL, DIM)
            self.assertEqual(self.store.load_snapshot(MODEL, DIM), before)
            self.assertEqual(self.store.counts(), {"documents": 1, "indexed_sections": 1})

    def test_failure_after_sql_inserts_rolls_back_bytes_index_and_audit(self):
        self.add()
        before = self.store.load_snapshot(MODEL, DIM)
        audit_count = len(self.store.recent_audit())
        with patch.object(self.store, "_state", side_effect=RuntimeError("simulated commit boundary failure")):
            with self.assertRaises(RuntimeError):
                self.store.append_source(source("Second.txt", b"Distinct second source."), chunks("Second.txt"), [[0, 1, 0]], MODEL, DIM)
        self.assertEqual(self.store.load_snapshot(MODEL, DIM), before)
        self.assertEqual(len(self.store.recent_audit()), audit_count)
        self.assertEqual(len(self.store.load_sources()), 1)

    def test_atomic_replace_snapshot_rollback_on_invalid_source_reference(self):
        self.add()
        with self.assertRaises(ValueError):
            self.store.replace_snapshot([source("Replacement.txt", b"New source bytes.")], chunks("Missing.txt"), [[1, 0, 0]], MODEL, DIM)
        self.assertEqual(self.store.load_sources()[0].document, "Safety.txt")
        self.assertEqual(self.store.load_snapshot(MODEL, DIM)[0][0]["source"], "Safety.txt")

    def test_registered_source_is_pending_until_index_rebuild(self):
        self.add()
        registered = source("Second.txt", b"Distinct second source.")
        result = self.store.store_source_unindexed(registered, "test-admin")
        self.assertEqual(result["status"], "pending")
        self.assertIsNone(self.store.load_snapshot(MODEL, DIM))
        self.assertTrue(all(item["status"] == "pending" for item in self.store.catalogue()))
        with self.assertRaises(IndexConfigurationError):
            self.store.append_source(source("Third.txt", b"A third unique source."), chunks("Third.txt"), [[1, 0, 0]], MODEL, DIM)
        self.store.replace_index(chunks() + chunks("Second.txt"), [[1, 0, 0], [0, 1, 0]], MODEL, DIM)
        self.assertEqual(self.store.counts()["documents"], 2)
        self.assertTrue(all(item["status"] == "indexed" for item in self.store.catalogue()))

    def test_sql_text_is_data_and_source_paths_rejected(self):
        name = "Policy'; DROP TABLE sources; --.txt"
        self.store.append_source(source(name, b"Literal SQL-looking source data."), chunks(name), [[1, 0, 0]], MODEL, DIM)
        self.assertEqual(self.store.load_sources()[0].document, name)
        with self.assertRaises(ValueError):
            self.store.store_source_unindexed(source("../../private.txt"))
        with self.assertRaises(ValueError):
            self.store.store_source_unindexed(SourceRecord(document="Secret.txt", content=b"content", source_url="https://user:password@example.org/private"))
        self.assertEqual(self.store.counts()["documents"], 1)

    def test_audit_excludes_credentials_and_body_details(self):
        self.store.audit_event("admin.login", "test-admin", "denied", details={"reason_code": "invalid_credentials"})
        for field in ("password", "access_token", "text", "error_body"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.store.audit_event("admin.login", "test-admin", "failure", details={field: "must-not-be-saved"})
        with self.assertRaises(ValueError):
            self.store.audit_event("admin.login", "test-admin", "failure", details={"reason_code": "raw error body contains private input"})
        self.assertNotIn("must-not-be-saved", json.dumps(self.store.recent_audit()))
        self.assertEqual(len(self.store.recent_audit()), 1)

    def test_online_backup_restores_stored_bytes_and_index(self):
        self.add()
        backup = self.store.backup(Path(self.temporary.name) / "backup.sqlite3")
        restored = KnowledgeStore(backup)
        self.assertEqual(restored.load_snapshot(MODEL, DIM), self.store.load_snapshot(MODEL, DIM))
        self.assertEqual(restored.load_sources(), self.store.load_sources())
        with self.assertRaises(ValueError):
            self.store.backup(self.path)
        with self.assertRaises(ValueError):
            self.store.backup(backup)

    def test_concurrent_appends_keep_one_matching_snapshot(self):
        failures = []
        def submit(number):
            try:
                document = f"Source-{number}.txt"
                self.store.append_source(source(document, f"Distinct source {number}".encode()), chunks(document), [[1, 0, 0]], MODEL, DIM)
            except Exception as exc:
                failures.append(exc)
        threads = [threading.Thread(target=submit, args=(number,)) for number in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(failures, [])
        self.assertEqual(self.store.counts(), {"documents": 6, "indexed_sections": 6})
        snapshot = self.store.load_snapshot(MODEL, DIM)
        self.assertEqual(len(snapshot[0]), len(snapshot[1]))

    def test_corrupt_vector_is_not_returned_as_a_valid_snapshot(self):
        self.add()
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("UPDATE vectors SET embedding=?", (b"bad",))
            connection.commit()
        self.assertIsNone(self.store.load_snapshot(MODEL, DIM))

    def test_empty_index_can_be_initialized_without_embeddings(self):
        self.assertIsNone(self.store.load_snapshot(MODEL, DIM))
        self.store.replace_index([], [], MODEL, DIM)
        self.assertEqual(self.store.load_snapshot(MODEL, DIM), ([], []))


if __name__ == "__main__":
    unittest.main()
