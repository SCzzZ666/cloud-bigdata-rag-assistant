import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

_tmpdir = tempfile.TemporaryDirectory()
_tmproot = Path(_tmpdir.name)
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmproot / 'test_edurag.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_tmproot / "uploads" / "raw")
os.environ["UPLOAD_PROCESSED_DIR"] = str(_tmproot / "uploads" / "processed")
os.environ["VECTOR_STORE_DIR"] = str(_tmproot / "vector_store" / "faiss_index")
os.environ["RAG_EMBEDDING_MODE"] = "mock"
os.environ["LLM_PROVIDER"] = "mock"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from docx import Document as DocxDocument
from reportlab.pdfgen import canvas
from sqlalchemy import select

from app.core.settings import settings
from app.database import Base, SessionLocal, engine, init_db
from app.main import app
from app.models import ChunkModel, MemoryItemModel, MessageModel, SessionModel, SessionSummaryModel, ToolCallLogModel, UserModel, UserProfileModel
from app.models.base import BaseModel
from app.memory import build_long_term_context, build_short_term_context, ensure_session, save_message, update_session_summary
from app.repositories import MemoryItemRepository, MessageRepository, ToolCallLogRepository, new_id
from app.tools.registry import get_registry
import rag.embedding as embedding_module
from rag.embedding import EmbeddingProvider
from rag.qa_chain import generate_chat_answer
from rag.retriever import Retriever


def tearDownModule():
    engine.dispose()
    _tmpdir.cleanup()


def assert_envelope(test_case, payload):
    test_case.assertEqual(set(payload.keys()), {"success", "data", "message", "error_code"})


def build_docx_bytes() -> bytes:
    buffer = BytesIO()
    document = DocxDocument()
    document.add_heading("Lifecycle Notes", level=1)
    document.add_paragraph("DOCX parsing should preserve paragraph text for chunking.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "phase"
    table.cell(0, 1).text = "testing"
    document.save(buffer)
    return buffer.getvalue()


def build_pdf_bytes() -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(72, 720, "PDF parsing should extract visible text from page one.")
    pdf.drawString(72, 700, "This document is used for Stage 2 rebuild acceptance.")
    pdf.save()
    return buffer.getvalue()


class ApiSmokeTest(unittest.TestCase):
    def setUp(self):
        Base.metadata.drop_all(bind=engine)
        BaseModel.metadata.drop_all(bind=engine)
        init_db()
        shutil.rmtree(settings.vector_store_dir, ignore_errors=True)
        shutil.rmtree(settings.upload_dir, ignore_errors=True)
        shutil.rmtree(settings.processed_dir, ignore_errors=True)

    def test_health_and_basic_envelope(self):
        with TestClient(app) as client:
            response = client.get("/health")
        payload = response.json()
        assert_envelope(self, payload)
        self.assertTrue(payload["success"])
        self.assertEqual(payload["data"]["status"], "ok")
        self.assertTrue(response.headers.get("X-Trace-ID"))

    def test_upload_and_rebuild_txt(self):
        with TestClient(app) as client:
            upload = client.post("/upload", files={"file": ("s1.txt", b"hello sprint 1 document", "text/plain")}).json()
            self.assertTrue(upload["success"])
            rebuild = client.post(f"/documents/{upload['data']['document_id']}/rebuild").json()
            self.assertTrue(rebuild["success"])
            stats = client.get("/stats").json()
            self.assertTrue(stats["success"])
            self.assertEqual(stats["data"]["document_count"], 1)

    def test_document_delete_triggers_reindex(self):
        with TestClient(app) as client:
            upload = client.post("/upload", files={"file": ("del.txt", b"cloud big data", "text/plain")}).json()["data"]
            client.post(f"/documents/{upload['document_id']}/rebuild")
            delete = client.delete(f"/documents/{upload['document_id']}").json()
        self.assertTrue(delete["success"])


class RepositoryCrudTest(unittest.TestCase):
    def setUp(self):
        Base.metadata.drop_all(bind=engine)
        BaseModel.metadata.drop_all(bind=engine)
        init_db()

    def test_user_session_and_message_tables_exist(self):
        with SessionLocal() as db:
            self.assertEqual(db.query(UserModel).count(), 0)
            self.assertEqual(db.query(MessageModel).count(), 0)
            self.assertEqual(db.query(ToolCallLogModel).count(), 0)

    def test_memory_and_tool_log_repositories(self):
        user = UserModel(id=new_id("usr"), username="mem_user", display_name="M", role="student", email=None, avatar_url=None)
        with SessionLocal() as db:
            db.add(user)
            db.commit()
        note = MemoryItemRepository().create({"id": new_id("mem"), "user_id": user.id, "item_type": "note", "content": "喜欢思维导图", "metadata": {"sources": ["a.txt"]}})
        self.assertEqual(len(MemoryItemRepository().list_by_user(user.id)), 1)
        ToolCallLogRepository().create_log(tool_name="search_course_knowledge", arguments={"query": "x"}, result_summary="ok", status="success", session_id="ses1", user_id=user.id)
        self.assertEqual(ToolCallLogRepository().failure_rate(), 0.0)

    def test_message_short_term_memory(self):
        ensure_session("ses_mem", "usr_mem")
        save_message("ses_mem", "user", "Hello cloud")
        save_message("ses_mem", "assistant", "Hi")
        context = build_short_term_context("ses_mem")
        self.assertEqual(len(context), 2)
        update_session_summary("ses_mem", "This is summary")
        summary = build_short_term_context("ses_mem")
        self.assertEqual(len(summary), 2)


class MemoryAndToolRegistryTest(unittest.TestCase):
    def setUp(self):
        Base.metadata.drop_all(bind=engine)
        BaseModel.metadata.drop_all(bind=engine)
        init_db()

    def test_tool_registry_has_core_tools(self):
        registry = get_registry()
        names = registry.list_names()
        self.assertIn("search_course_knowledge", names)
        self.assertIn("get_learning_history", names)
        self.assertIn("save_learning_note", names)
        self.assertIn("get_task_status", names)

    def test_memory_context_uses_profile_and_notes(self):
        from app.services.memory_service import MemoryService
        from app.repositories import UserRepository

        user_repo = UserRepository()
        user = user_repo.create({"id": new_id("usr"), "username": "profile_user", "display_name": "Profile", "role": "student", "email": None})
        MemoryService().update_profile(user.id, {"memory_enabled": True, "style": "concise"}, True)
        MemoryService().create_item(user.id, "喜欢用表格整理知识", "note", ["notes.txt"])
        ctx = build_long_term_context(user.id, "如何整理知识？")
        self.assertTrue(ctx)
        self.assertEqual(ctx[0]["item_type"], "profile")


class AgentGraphTest(unittest.TestCase):
    def setUp(self):
        from rag.agent.graph import build_agent_graph

        self.build_graph = build_agent_graph
        Base.metadata.drop_all(bind=engine)
        BaseModel.metadata.drop_all(bind=engine)
        init_db()
        shutil.rmtree(settings.vector_store_dir, ignore_errors=True)
        shutil.rmtree(settings.upload_dir, ignore_errors=True)
        shutil.rmtree(settings.processed_dir, ignore_errors=True)

    def _run(self, hybrid, question):
        from rag.agent.graph import run_agent
        from rag.agent.state import initial_state

        state = initial_state(question, session_id="ses_t", model="deepseek")
        return run_agent(hybrid, state)

    def test_simple_question_completes_with_one_retrieval(self):
        class FixedHybridRetriever:
            def __init__(self, chunks):
                self.chunks = chunks
                self.call_count = 0
            def __call__(self, question, top_k=5):
                self.call_count += 1
                return [
                    {
                        "chunk_id": c["chunk_id"],
                        "document_id": c["document_id"],
                        "content": c["content"],
                        "score": 1.0,
                        "source": {"filename": c["filename"], "page": c["page"], "chunk_index": c["chunk_index"]},
                    }
                    for c in self.chunks[:top_k]
                ]
        hybrid = FixedHybridRetriever([
            {"chunk_id": "chunk_doc_a_0001", "document_id": "doc_a", "filename": "cloud.txt", "page": 1, "chunk_index": 1, "content": "云计算的五个基本特征包括按需自助服务、广泛的网络访问、资源池化、快速弹性伸缩和可计量服务。"},
        ])
        result = self._run(hybrid, "云计算的五个基本特征是什么？")
        self.assertEqual(result["intent"], "knowledge_qa")
        self.assertGreater(len(result["sources"]), 0)
        self.assertEqual(result["retrieval_grade"], "relevant")
        self.assertEqual(hybrid.call_count, 1)

    def test_off_topic_question_refuses_without_retrieval(self):
        class FixedHybridRetriever:
            def __init__(self, chunks):
                self.chunks = chunks
                self.call_count = 0
            def __call__(self, question, top_k=5):
                self.call_count += 1
                return []
        hybrid = FixedHybridRetriever([])
        result = self._run(hybrid, "！")
        self.assertEqual(result["intent"], "off_topic")
        self.assertEqual(hybrid.call_count, 0)
        self.assertEqual(result["sources"], [])

    def test_agent_graph_renders_mermaid(self):
        from rag.agent.graph import draw_agent_graph
        mermaid = draw_agent_graph(lambda q, k=5: [])
        self.assertIn("graph TD", mermaid)


class AlembicMigrationTest(unittest.TestCase):
    def _config(self) -> Config:
        config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        config.set_main_option("script_location", str(Path(__file__).resolve().parents[2] / "migrations"))
        return config

    def test_upgrade_and_downgrade(self):
        db_path = _tmproot / "migrate.db"
        os.environ["EDURAG_MIGRATION_DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
        try:
            command.upgrade(self._config(), "head")
            with sqlite3.connect(db_path) as conn:
                tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertIn("messages", tables)
                self.assertIn("tool_calls", tables)
            command.downgrade(self._config(), "base")
        finally:
            os.environ.pop("EDURAG_MIGRATION_DATABASE_URL", None)


if __name__ == "__main__":
    unittest.main()