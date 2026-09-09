"""Unit tests for the async document-processing task runner (Sprint 5)."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

_tmpdir = tempfile.TemporaryDirectory()
_tmproot = Path(_tmpdir.name)
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmproot / 'test_tasks.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_tmproot / "uploads" / "raw")
os.environ["UPLOAD_PROCESSED_DIR"] = str(_tmproot / "uploads" / "processed")
os.environ["VECTOR_STORE_DIR"] = str(_tmproot / "vector_store" / "faiss_index")
os.environ["RAG_EMBEDDING_MODE"] = "mock"
os.environ["LLM_PROVIDER"] = "mock"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root

from sqlalchemy import text

from app.database import Base, SessionLocal, engine, init_db
from app.models import ChunkModel, DocumentModel
from app.models.base import BaseModel
from app.repositories.task_repository import TaskRepository, task_to_dict
from app.services.document_service import create_uploaded_document
from app.tasks.runner import create_task, enqueue_document_processing
from app.tools.task_tools import GetTaskStatusTool


def setUpModule():
    Base.metadata.drop_all(bind=engine)
    BaseModel.metadata.drop_all(bind=engine)
    init_db()


def tearDownModule():
    engine.dispose()


def _clear_tables():
    with engine.begin() as conn:
        for table in ("tasks", "documents", "chunks"):
            conn.execute(text(f"DELETE FROM {table}"))


class TaskStateMachineTest(unittest.TestCase):
    def setUp(self):
        _clear_tables()

    def test_create_and_update_task_state_machine(self):
        task = create_task("doc_x")
        repo = TaskRepository()
        row = repo.get_task(task["task_id"])
        self.assertEqual(row.status, "PENDING")
        self.assertEqual(row.progress, 0.0)

        repo.update(task["task_id"], {"status": "EMBEDDING", "current_step": "EMBEDDING", "progress": 60.0})
        row = repo.get_task(task["task_id"])
        self.assertEqual(row.status, "EMBEDDING")
        self.assertEqual(row.progress, 60.0)
        self.assertEqual(task_to_dict(row)["task_id"], task["task_id"])


class AsyncProcessingTest(unittest.TestCase):
    def setUp(self):
        _clear_tables()

    def test_enqueue_processes_document_to_completion(self):
        document = create_uploaded_document(
            "notes.txt",
            len(b"hello cloud big data world"),
            "txt",
            content=b"hello cloud big data world",
        )
        task = enqueue_document_processing(document.document_id)
        repo = TaskRepository()

        deadline = time.time() + 10
        row = None
        while time.time() < deadline:
            row = repo.get_task(task["task_id"])
            if row.status in ("COMPLETED", "FAILED"):
                break
            time.sleep(0.05)

        self.assertIsNotNone(row)
        self.assertEqual(row.status, "COMPLETED", f"task failed: {row.error}")
        self.assertEqual(row.progress, 100.0)

        with SessionLocal() as db:
            processed = db.get(DocumentModel, document.document_id)
            self.assertEqual(processed.status, "processed")
            self.assertGreater(processed.chunk_count, 0)
            chunk_count = db.query(ChunkModel).filter(ChunkModel.document_id == document.document_id).count()
            self.assertGreater(chunk_count, 0)


class GetTaskStatusToolTest(unittest.TestCase):
    def setUp(self):
        _clear_tables()

    def test_get_task_status_returns_row(self):
        task = create_task("doc_y")
        tool = GetTaskStatusTool()
        result = tool.execute(task_id=task["task_id"])
        self.assertTrue(result.success)
        self.assertEqual(result.data["status"], "PENDING")

    def test_get_task_status_unknown_task(self):
        tool = GetTaskStatusTool()
        result = tool.execute(task_id="task_nope")
        self.assertFalse(result.success)
        self.assertEqual(result.error_code, "TASK_NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
