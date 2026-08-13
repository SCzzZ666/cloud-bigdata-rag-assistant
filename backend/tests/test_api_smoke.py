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
from app.models import (
    ChunkModel,
    MemoryItemModel,
    SessionModel,
    SessionSummaryModel,
    UserModel,
    UserProfileModel,
)
from app.models.base import BaseModel
from app.repositories import (
    MemoryItemRepository,
    SessionRepository,
    SessionSummaryRepository,
    UserProfileRepository,
    UserRepository,
    new_id,
)
from app.repositories.document_repository import DocumentRepository
import rag.embedding as embedding_module
from rag.embedding import EmbeddingProvider
from rag.hybrid_store import load_or_build_bm25
from rag.qa_chain import generate_chat_answer
from rag.retriever import Retriever
from rag.vector_store import FaissVectorStore

MIGRATED_DB = _tmproot / "migrated.db"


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

    def test_health_uses_unified_response(self):
        with TestClient(app) as client:
            response = client.get("/health")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        assert_envelope(self, payload)
        self.assertTrue(payload["success"])
        self.assertEqual(payload["data"], {"status": "ok"})
        self.assertIsNone(payload["error_code"])

    def test_upload_document_is_persisted_saved_and_listed(self):
        with TestClient(app) as client:
            upload = client.post(
                "/upload",
                files={"file": ("course.txt", b"hello database", "text/plain")},
            )
            documents = client.get("/documents")

        upload_payload = upload.json()
        assert_envelope(self, upload_payload)
        self.assertTrue(upload_payload["success"])
        self.assertEqual(upload_payload["data"]["filename"], "course.txt")
        document_id = upload_payload["data"]["document_id"]
        self.assertTrue((Path(settings.upload_dir) / document_id / "course.txt").exists())

        documents_payload = documents.json()
        assert_envelope(self, documents_payload)
        self.assertEqual(len(documents_payload["data"]), 1)
        self.assertEqual(documents_payload["data"][0]["document_id"], document_id)

    def test_upload_rejects_unsupported_and_empty_files(self):
        with TestClient(app) as client:
            xlsx = client.post("/upload", files={"file": ("bad.xlsx", b"abc", "application/octet-stream")})
            doc = client.post("/upload", files={"file": ("bad.doc", b"abc", "application/msword")})
            empty = client.post("/upload", files={"file": ("empty.txt", b"", "text/plain")})

        self.assertEqual(xlsx.json()["error_code"], "UPLOAD_FILE_TYPE_UNSUPPORTED")
        self.assertEqual(doc.json()["error_code"], "UPLOAD_FILE_TYPE_UNSUPPORTED")
        self.assertEqual(empty.json()["error_code"], "UPLOAD_FILE_EMPTY")

    def test_document_persists_across_new_test_client(self):
        with TestClient(app) as client:
            upload = client.post(
                "/upload",
                files={"file": ("persist.txt", b"persistent document", "text/plain")},
            )
            document_id = upload.json()["data"]["document_id"]

        with TestClient(app) as client:
            documents = client.get("/documents")

        document_ids = [item["document_id"] for item in documents.json()["data"]]
        self.assertIn(document_id, document_ids)

    def test_rebuild_processes_txt_chunks_json_faiss_retrieval_and_deduplicates(self):
        with TestClient(app) as client:
            upload = client.post(
                "/upload",
                files={
                    "file": (
                        "rebuild.txt",
                        (
                            "Software development lifecycle includes requirements analysis, "
                            "design, coding, testing, deployment, and maintenance.\n\n"
                            "Agile development emphasizes iterative delivery and feedback."
                        ).encode("utf-8"),
                        "text/plain",
                    )
                },
            )
            document_id = upload.json()["data"]["document_id"]
            first_rebuild = client.post(f"/documents/{document_id}/rebuild")
            second_rebuild = client.post(f"/documents/{document_id}/rebuild")

        first_payload = first_rebuild.json()
        second_payload = second_rebuild.json()
        assert_envelope(self, first_payload)
        self.assertTrue(first_payload["success"])
        self.assertEqual(first_payload["data"]["status"], "processed")
        self.assertGreater(first_payload["data"]["chunk_count"], 0)
        self.assertEqual(second_payload["data"]["chunk_count"], first_payload["data"]["chunk_count"])

        with SessionLocal() as db:
            chunks = db.scalars(select(ChunkModel).where(ChunkModel.document_id == document_id)).all()
        self.assertEqual(len(chunks), first_payload["data"]["chunk_count"])
        self.assertEqual([chunk.chunk_index for chunk in chunks], list(range(1, len(chunks) + 1)))

        self.assertTrue((Path(settings.processed_dir) / f"{document_id}.json").exists())
        self.assertTrue((Path(settings.vector_store_dir) / "index.faiss").exists())
        self.assertTrue((Path(settings.vector_store_dir) / "metadata.json").exists())

        retriever = Retriever(
            index_dir=settings.vector_store_dir,
            embedding_provider=EmbeddingProvider(mode="mock"),
        )
        retrieved_chunks = retriever.retrieve("What does agile development emphasize?", top_k=5)
        self.assertGreater(len(retrieved_chunks), 0)
        self.assertLessEqual(len(retrieved_chunks), 5)
        self.assertEqual(retrieved_chunks[0]["document_id"], document_id)
        self.assertIn("score", retrieved_chunks[0])
        self.assertGreaterEqual(retrieved_chunks[0]["score"], 0)
        self.assertLessEqual(retrieved_chunks[0]["score"], 1)

    def test_rebuild_processes_docx_and_pdf(self):
        cases = [
            ("sample.docx", build_docx_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            ("sample.pdf", build_pdf_bytes(), "application/pdf"),
        ]

        for filename, content, media_type in cases:
            with self.subTest(filename=filename):
                with TestClient(app) as client:
                    upload = client.post("/upload", files={"file": (filename, content, media_type)})
                    document_id = upload.json()["data"]["document_id"]
                    rebuild = client.post(f"/documents/{document_id}/rebuild")

                payload = rebuild.json()
                assert_envelope(self, payload)
                self.assertTrue(payload["success"])
                self.assertEqual(payload["data"]["status"], "processed")
                self.assertGreater(payload["data"]["chunk_count"], 0)
                self.assertTrue((Path(settings.upload_dir) / document_id / filename).exists())
                self.assertTrue((Path(settings.processed_dir) / f"{document_id}.json").exists())

    def test_real_embedding_mode_fails_when_local_model_is_missing(self):
        missing_model_path = _tmproot / "models" / "missing-bge"
        with self.assertRaises(FileNotFoundError):
            EmbeddingProvider(model_name=str(missing_model_path), mode="real")

    def test_relative_embedding_model_path_resolves_from_project_root(self):
        provider = EmbeddingProvider(model_name="models/bge-small-zh-v1.5", mode="mock")

        self.assertTrue(Path(provider.model_name).is_absolute())
        self.assertTrue(provider.model_name.endswith(str(Path("models") / "bge-small-zh-v1.5")))

    def test_qa_chain_refuses_when_sources_are_unreliable(self):
        answer = generate_chat_answer(
            question="What is outside the course material?",
            retrieved_chunks=[
                {
                    "chunk_id": "chunk_doc_001_0001",
                    "document_id": "doc_001",
                    "content": "weak source",
                    "score": 0.01,
                    "source": {"filename": "weak.txt", "page": None, "chunk_index": 1},
                }
            ],
            model="deepseek",
        )

        self.assertEqual(answer["sources"], [])
        self.assertIn("无法找到足够可靠", answer["answer"])

    def test_chat_query_returns_vector_index_not_ready_without_faiss(self):
        with TestClient(app) as client:
            chat = client.post("/chat/query", json={"question": "What is the software lifecycle?", "top_k": 5})

        payload = chat.json()
        assert_envelope(self, payload)
        self.assertFalse(payload["success"])
        self.assertEqual(payload["error_code"], "VECTOR_INDEX_NOT_READY")

    def test_chat_query_wraps_missing_embedding_model_error(self):
        with TestClient(app) as client:
            upload = client.post(
                "/upload",
                files={
                    "file": (
                        "missing-model-chat.txt",
                        b"Cloud computing includes measured service and rapid elasticity.",
                        "text/plain",
                    )
                },
            )
            document_id = upload.json()["data"]["document_id"]
            rebuild = client.post(f"/documents/{document_id}/rebuild")
            self.assertTrue(rebuild.json()["success"])

            previous_mode = os.environ.get("RAG_EMBEDDING_MODE")
            previous_path = os.environ.get("RAG_EMBEDDING_MODEL_PATH")
            os.environ["RAG_EMBEDDING_MODE"] = "real"
            os.environ["RAG_EMBEDDING_MODEL_PATH"] = "models/definitely-missing-bge"
            embedding_module._DEFAULT_PROVIDER = None
            try:
                chat = client.post("/chat/query", json={"question": "What are the cloud features?", "top_k": 5})
            finally:
                if previous_mode is None:
                    os.environ.pop("RAG_EMBEDDING_MODE", None)
                else:
                    os.environ["RAG_EMBEDDING_MODE"] = previous_mode
                if previous_path is None:
                    os.environ.pop("RAG_EMBEDDING_MODEL_PATH", None)
                else:
                    os.environ["RAG_EMBEDDING_MODEL_PATH"] = previous_path
                embedding_module._DEFAULT_PROVIDER = None

        payload = chat.json()
        assert_envelope(self, payload)
        self.assertFalse(payload["success"])
        self.assertEqual(payload["error_code"], "QA_CHAIN_FAILED")
        self.assertIn("embedding", payload["message"])

    def test_chat_query_uses_faiss_qa_chain_persists_log_and_updates_stats(self):
        with TestClient(app) as client:
            upload = client.post(
                "/upload",
                files={
                    "file": (
                        "chat.txt",
                        (
                            "Cloud computing has five essential characteristics: on-demand self-service, "
                            "broad network access, resource pooling, rapid elasticity, and measured service."
                        ).encode("utf-8"),
                        "text/plain",
                    )
                },
            )
            document_id = upload.json()["data"]["document_id"]
            rebuild = client.post(f"/documents/{document_id}/rebuild")
            self.assertTrue(rebuild.json()["success"])

            before_stats = client.get("/stats").json()["data"]
            chat = client.post("/chat/query", json={"question": "What are the cloud computing characteristics?", "top_k": 5})
            logs = client.get("/logs")
            after_stats = client.get("/stats").json()["data"]

        chat_payload = chat.json()
        assert_envelope(self, chat_payload)
        self.assertTrue(chat_payload["success"])
        self.assertEqual(chat_payload["data"]["question"], "What are the cloud computing characteristics?")
        self.assertTrue(chat_payload["data"]["answer"])
        self.assertIsInstance(chat_payload["data"]["sources"], list)
        self.assertGreater(len(chat_payload["data"]["sources"]), 0)
        source = chat_payload["data"]["sources"][0]
        self.assertEqual(set(source.keys()), {"filename", "page", "chunk_index", "score", "preview"})
        self.assertTrue(source["preview"])

        logs_payload = logs.json()
        assert_envelope(self, logs_payload)
        self.assertEqual(len(logs_payload["data"]), 1)
        self.assertEqual(logs_payload["data"][0]["question"], "What are the cloud computing characteristics?")

        self.assertEqual(before_stats["question_count"], 0)
        self.assertEqual(after_stats["question_count"], 1)
        self.assertIsNotNone(after_stats["latest_question_time"])


# ---------------------------------------------------------------------------
# Sprint 3: LangGraph agent
# ---------------------------------------------------------------------------


def _agent_corpus():
    return [
        {
            "chunk_id": "chunk_doc_agent_0001",
            "document_id": "doc_agent",
            "filename": "rag_agent.txt",
            "page": 1,
            "chunk_index": 1,
            "content": "云计算的五大特征包括按需自助服务、广泛网络访问、资源池化、快速弹性伸缩和可计量服务。",
            "metadata": {"source": "rag_agent.txt"},
        },
        {
            "chunk_id": "chunk_doc_agent_0002",
            "document_id": "doc_agent",
            "filename": "rag_agent.txt",
            "page": 2,
            "chunk_index": 2,
            "content": "MapReduce 把任务分为 Map 与 Reduce 两个阶段，用于大规模离线数据处理。",
            "metadata": {"source": "rag_agent.txt"},
        },
        {
            "chunk_id": "chunk_doc_agent_0003",
            "document_id": "doc_agent",
            "filename": "rag_agent.txt",
            "page": 3,
            "chunk_index": 3,
            "content": "对象存储适合保存海量非结构化数据，例如图片、日志与课程资料。",
            "metadata": {"source": "rag_agent.txt"},
        },
    ]


class FixedHybridRetriever:
    """Deterministic retriever for agent tests (no faiss/BM25 needed)."""

    def __init__(self, chunks, empty_queries=()):
        self.chunks = chunks
        self.empty_queries = set(empty_queries)
        self.call_count = 0

    def __call__(self, question, top_k=5):
        self.call_count += 1
        if question in self.empty_queries:
            return []
        return [
            {
                "chunk_id": chunk["chunk_id"],
                "document_id": chunk["document_id"],
                "content": chunk["content"],
                "score": round(1.0 - index * 0.01, 6),
                "source": {
                    "filename": chunk["filename"],
                    "page": chunk["page"],
                    "chunk_index": chunk["chunk_index"],
                },
            }
            for index, chunk in enumerate(self.chunks[:top_k])
        ]


class AgentGraphTest(unittest.TestCase):
    """Sprint 3 acceptance: simple / complex / retry / refusal paths."""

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
        hybrid = FixedHybridRetriever(_agent_corpus())
        result = self._run(hybrid, "云计算的五个基本特征是什么？")
        self.assertEqual(result["intent"], "knowledge_qa")
        self.assertGreater(result["confidence"], 0)
        self.assertGreater(len(result["sources"]), 0)
        self.assertEqual(result["retrieval_grade"], "relevant")
        self.assertEqual(result["retry_count"], 0)
        # agent makes exactly 1 retrieval + 1 tool-select call
        self.assertEqual(hybrid.call_count, 1)
        self.assertGreaterEqual(len(result["tool_calls"]), 2)

    def test_complex_summary_question_produces_plan(self):
        hybrid = FixedHybridRetriever(_agent_corpus())
        result = self._run(hybrid, "请总结云计算的五大特征，并对比对象存储与关系数据库")
        self.assertEqual(result["intent"], "comparison")
        self.assertGreater(len(result["task_plan"]), 1)
        # multi-step plan still completes with a sourced answer
        self.assertGreater(len(result["sources"]), 0)

    def test_low_quality_recall_retries_then_refuses(self):
        # a retriever that always returns irrelevant content for this query
        hybrid = FixedHybridRetriever(
            [
                {
                    "chunk_id": "chunk_doc_irrelevant_0001",
                    "document_id": "doc_irrelevant",
                    "filename": "unrelated.txt",
                    "page": 1,
                    "chunk_index": 1,
                    "content": "今天天气很好，适合去公园散步。",
                    "metadata": {"source": "unrelated.txt"},
                }
            ]
        )
        result = self._run(hybrid, "MapReduce 的原理是什么？")
        self.assertEqual(result["retry_count"], 2)
        self.assertIn(result["retrieval_grade"], {"exhausted", "irrelevant"})
        self.assertEqual(result["sources"], [])
        self.assertIn("无法", result["answer"])

    def test_empty_recall_returns_refusal_without_retry_loop(self):
        hybrid = FixedHybridRetriever(_agent_corpus(), empty_queries={"完全不存在的主题"})
        result = self._run(hybrid, "完全不存在的主题")
        self.assertEqual(result["retrieval_grade"], "empty")
        self.assertEqual(result["retry_count"], 0)
        self.assertIn("无法", result["answer"])

    def test_off_topic_question_refuses_without_retrieval(self):
        hybrid = FixedHybridRetriever(_agent_corpus())
        result = self._run(hybrid, "！")
        self.assertEqual(result["intent"], "off_topic")
        self.assertEqual(hybrid.call_count, 0)
        self.assertEqual(result["sources"], [])
        self.assertIn("无法", result["answer"])

    def test_agent_graph_renders_mermaid(self):
        from rag.agent.graph import draw_agent_graph

        mermaid = draw_agent_graph(lambda q, k=5: [])
        self.assertIn("graph TD", mermaid)

    def test_delete_existing_document_cleans_database_files_stats_and_index(self):
        with TestClient(app) as client:
            upload = client.post(
                "/upload",
                files={
                    "file": (
                        "delete-target.txt",
                        b"Cloud deletion target has temporary content for vector cleanup.",
                        "text/plain",
                    )
                },
            )
            document_id = upload.json()["data"]["document_id"]
            rebuild = client.post(f"/documents/{document_id}/rebuild")
            self.assertTrue(rebuild.json()["success"])
            before_stats = client.get("/stats").json()["data"]

            delete = client.delete(f"/documents/{document_id}")
            documents = client.get("/documents")
            after_stats = client.get("/stats").json()["data"]
            chat = client.post("/chat/query", json={"question": "What is the deletion target?", "top_k": 5})

        payload = delete.json()
        assert_envelope(self, payload)
        self.assertTrue(payload["success"])
        self.assertEqual(payload["message"], "Document deleted successfully.")
        self.assertEqual(payload["data"], {"document_id": document_id, "deleted": True})

        document_ids = [item["document_id"] for item in documents.json()["data"]]
        self.assertNotIn(document_id, document_ids)

        with SessionLocal() as db:
            chunks = db.scalars(select(ChunkModel).where(ChunkModel.document_id == document_id)).all()
        self.assertEqual(chunks, [])
        self.assertFalse((Path(settings.upload_dir) / document_id).exists())
        self.assertFalse((Path(settings.processed_dir) / f"{document_id}.json").exists())

        self.assertEqual(before_stats["document_count"], 1)
        self.assertGreater(before_stats["chunk_count"], 0)
        self.assertEqual(after_stats["document_count"], 0)
        self.assertEqual(after_stats["chunk_count"], 0)
        self.assertFalse((Path(settings.vector_store_dir) / "index.faiss").exists())
        self.assertFalse((Path(settings.vector_store_dir) / "metadata.json").exists())
        self.assertEqual(chat.json()["error_code"], "VECTOR_INDEX_NOT_READY")

    def test_delete_missing_document_returns_failure_envelope(self):
        with TestClient(app) as client:
            response = client.delete("/documents/doc_missing")

        payload = response.json()
        assert_envelope(self, payload)
        self.assertFalse(payload["success"])
        self.assertIsNone(payload["data"])
        self.assertEqual(payload["message"], "Document not found.")
        self.assertEqual(payload["error_code"], "DOCUMENT_NOT_FOUND")

    def test_delete_rebuilds_index_from_remaining_chunks_and_chat_excludes_deleted_source(self):
        with TestClient(app) as client:
            deleted_upload = client.post(
                "/upload",
                files={
                    "file": (
                        "deleted-source.txt",
                        b"Deleted source content should disappear from the vector index.",
                        "text/plain",
                    )
                },
            )
            deleted_id = deleted_upload.json()["data"]["document_id"]
            kept_upload = client.post(
                "/upload",
                files={
                    "file": (
                        "kept-source.txt",
                        b"Kept source content remains available after deleting another document.",
                        "text/plain",
                    )
                },
            )
            kept_id = kept_upload.json()["data"]["document_id"]
            self.assertTrue(client.post(f"/documents/{deleted_id}/rebuild").json()["success"])
            self.assertTrue(client.post(f"/documents/{kept_id}/rebuild").json()["success"])

            delete = client.delete(f"/documents/{deleted_id}")
            chat = client.post("/chat/query", json={"question": "Which source content remains available?", "top_k": 5})

        self.assertTrue(delete.json()["success"])
        self.assertTrue((Path(settings.vector_store_dir) / "index.faiss").exists())
        self.assertTrue((Path(settings.vector_store_dir) / "metadata.json").exists())

        retriever = Retriever(
            index_dir=settings.vector_store_dir,
            embedding_provider=EmbeddingProvider(mode="mock"),
        )
        retrieved_chunks = retriever.retrieve("source content", top_k=5)
        self.assertGreater(len(retrieved_chunks), 0)
        self.assertNotIn(deleted_id, [item["document_id"] for item in retrieved_chunks])
        self.assertIn(kept_id, [item["document_id"] for item in retrieved_chunks])

        chat_payload = chat.json()
        assert_envelope(self, chat_payload)
        self.assertTrue(chat_payload["success"])
        filenames = [source["filename"] for source in chat_payload["data"]["sources"]]
        self.assertNotIn("deleted-source.txt", filenames)
        self.assertIn("kept-source.txt", filenames)

    def test_stats_document_count_changes_after_upload(self):
        with TestClient(app) as client:
            before = client.get("/stats").json()["data"]
            client.post("/upload", files={"file": ("stats.txt", b"stats document", "text/plain")})
            after = client.get("/stats").json()["data"]

        self.assertEqual(before["document_count"], 0)
        self.assertEqual(after["document_count"], 1)


class RepositoryCrudTest(unittest.TestCase):
    """Sprint 1: repository layer CRUD over users/sessions/profiles/memory."""

    def setUp(self):
        Base.metadata.drop_all(bind=engine)
        BaseModel.metadata.drop_all(bind=engine)
        init_db()

    def test_user_repository_full_crud_flow(self):
        repo = UserRepository()
        username = "student_01"
        self.assertFalse(repo.username_exists(username))

        user = repo.create(
            {
                "id": new_id("usr"),
                "username": username,
                "display_name": "学生一",
                "role": "student",
                "email": "stu1@example.com",
            }
        )
        self.assertTrue(repo.username_exists(username))
        self.assertIsNotNone(repo.get(user.id))
        self.assertEqual(repo.get_by_username(username).id, user.id)

        updated = repo.update(user.id, {"display_name": "学生一号", "role": "teacher"})
        self.assertEqual(updated.display_name, "学生一号")
        self.assertEqual(updated.role, "teacher")

        self.assertEqual(repo.count(), 1)
        self.assertTrue(repo.exists(user.id))
        self.assertTrue(repo.delete(user.id))
        self.assertFalse(repo.exists(user.id))
        self.assertFalse(repo.delete(user.id))

    def test_duplicate_username_is_rejected_by_unique_constraint(self):
        repo = UserRepository()
        repo.create({"id": new_id("usr"), "username": "dup_user", "display_name": "Dup", "role": "student"})
        with self.assertRaises(Exception):
            repo.create({"id": new_id("usr"), "username": "dup_user", "display_name": "Dup2", "role": "student"})

    def test_session_repository_lists_and_filters_by_user(self):
        user_repo = UserRepository()
        user = user_repo.create({"id": new_id("usr"), "username": "session_owner", "display_name": "Owner", "role": "student"})

        session_repo = SessionRepository()
        s1 = session_repo.create({"id": new_id("ses"), "user_id": user.id, "title": "第一次会话", "state": "active"})
        s2 = session_repo.create({"id": new_id("ses"), "user_id": user.id, "title": "第二次会话", "state": "active"})

        self.assertEqual(session_repo.count_by_user(user.id), 2)
        self.assertEqual({s.id for s in session_repo.list_by_user(user.id)}, {s1.id, s2.id})

        changed = session_repo.update(s1.id, {"state": "closed"})
        self.assertEqual(changed.state, "closed")

    def test_profile_and_memory_repositories(self):
        user_repo = UserRepository()
        user = user_repo.create({"id": new_id("usr"), "username": "memory_user", "display_name": "M", "role": "student"})

        profile_repo = UserProfileRepository()
        profile_repo.create(
            {"id": new_id("prf"), "user_id": user.id, "preferences": {"style": "concise", "language": "zh"}}
        )
        fetched = profile_repo.get_by_user(user.id)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.preferences["style"], "concise")

        memory_repo = MemoryItemRepository()
        memory_repo.create(
            {
                "id": new_id("mem"),
                "user_id": user.id,
                "item_type": "note",
                "content": "喜欢思维导图",
                "metadata": {"source": "chat"},
            }
        )
        items = memory_repo.list_by_user(user.id, item_type="note")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].content, "喜欢思维导图")

    def test_session_summary_repository(self):
        session_repo = SessionRepository()
        session = session_repo.create({"id": new_id("ses"), "user_id": None, "title": "Summary 会话", "state": "active"})

        summary_repo = SessionSummaryRepository()
        summary_repo.create({"id": new_id("sum"), "session_id": session.id, "summary": "用户咨询了云计算课程", "token_count": 42})
        summaries = summary_repo.list_by_session(session.id)
        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0].summary, "用户咨询了云计算课程")

    def test_document_repository_reads_existing_table(self):
        repo = DocumentRepository()
        self.assertEqual(repo.count(), 0)
        self.assertEqual(repo.list_all(), [])
        self.assertEqual(repo.get_document_id_list(), [])


class UserSessionApiTest(unittest.TestCase):
    """Sprint 1: user/session CRUD APIs with the unified envelope."""

    def setUp(self):
        Base.metadata.drop_all(bind=engine)
        BaseModel.metadata.drop_all(bind=engine)
        init_db()
        shutil.rmtree(settings.vector_store_dir, ignore_errors=True)
        shutil.rmtree(settings.upload_dir, ignore_errors=True)
        shutil.rmtree(settings.processed_dir, ignore_errors=True)

    def test_user_crud_api_round_trip(self):
        with TestClient(app) as client:
            created = client.post(
                "/users",
                json={"username": "api_user", "display_name": "接口用户", "role": "student", "email": "api@example.com"},
            )
            created_payload = created.json()
            self.assertTrue(created_payload["success"])
            self.assertIsNone(created_payload["error_code"])
            user_id = created_payload["data"]["id"]
            self.assertTrue(user_id.startswith("usr_"))

            fetched = client.get(f"/users/{user_id}").json()
            self.assertTrue(fetched["success"])
            self.assertEqual(fetched["data"]["username"], "api_user")

            listed = client.get("/users").json()
            self.assertTrue(listed["success"])
            self.assertEqual(listed["data"]["total"], 1)
            self.assertEqual(listed["data"]["items"][0]["username"], "api_user")

            updated = client.patch(f"/users/{user_id}", json={"display_name": "新名字"}).json()
            self.assertTrue(updated["success"])
            self.assertEqual(updated["data"]["display_name"], "新名字")

            deleted = client.delete(f"/users/{user_id}").json()
            self.assertTrue(deleted["success"])
            self.assertFalse(client.get(f"/users/{user_id}").json()["success"])

    def test_duplicate_username_returns_unified_error_envelope(self):
        with TestClient(app) as client:
            payload = client.post("/users", json={"username": "dup_api", "role": "student"}).json()
            self.assertTrue(payload["success"])
            payload = client.post("/users", json={"username": "dup_api", "role": "student"}).json()
            self.assertFalse(payload["success"])
            self.assertEqual(payload["error_code"], "USERNAME_ALREADY_EXISTS")
            assert_envelope(self, payload)

    def test_delete_missing_user_returns_404_envelope(self):
        with TestClient(app) as client:
            response = client.delete("/users/usr_missing")
        payload = response.json()
        self.assertEqual(response.status_code, 404)
        self.assertFalse(payload["success"])
        self.assertEqual(payload["error_code"], "USER_NOT_FOUND")

    def test_session_api_crud_and_user_filter(self):
        with TestClient(app) as client:
            user = client.post("/users", json={"username": "session_api", "role": "student"}).json()["data"]

            created = client.post("/sessions", json={"user_id": user["id"], "title": "RAG 问答会话"}).json()
            self.assertTrue(created["success"])
            session_id = created["data"]["id"]
            self.assertTrue(session_id.startswith("ses_"))
            self.assertEqual(created["data"]["state"], "active")

            listed = client.get(f"/sessions?user_id={user['id']}").json()
            self.assertEqual(listed["data"]["total"], 1)

            updated = client.patch(f"/sessions/{session_id}", json={"state": "closed"}).json()
            self.assertEqual(updated["data"]["state"], "closed")

            deleted = client.delete(f"/sessions/{session_id}").json()
            self.assertTrue(deleted["success"])
            self.assertFalse(client.get(f"/sessions/{session_id}").json()["success"])

    def test_validation_error_returns_unified_envelope(self):
        with TestClient(app) as client:
            response = client.post("/users", json={"username": "x!"})
        payload = response.json()
        self.assertEqual(response.status_code, 422)
        self.assertFalse(payload["success"])
        self.assertEqual(payload["error_code"], "VALIDATION_ERROR")
        assert_envelope(self, payload)

    def test_trace_id_header_on_health(self):
        with TestClient(app) as client:
            response = client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers.get("X-Trace-ID"))
        self.assertEqual(response.headers.get("X-Trace-ID", "").count("-"), 0)

    def test_legacy_document_flow_still_works_alongside_new_tables(self):
        with TestClient(app) as client:
            upload = client.post("/upload", files={"file": ("s1.txt", b"hello sprint 1 document", "text/plain")}).json()
            self.assertTrue(upload["success"])
            self.assertEqual(upload["data"]["status"], "uploaded")

            rebuild = client.post(f"/documents/{upload['data']['document_id']}/rebuild").json()
            self.assertTrue(rebuild["success"])
            self.assertGreater(rebuild["data"]["chunk_count"], 0)

            stats = client.get("/stats").json()
            self.assertTrue(stats["success"])
            self.assertEqual(stats["data"]["document_count"], 1)


class AlembicMigrationTest(unittest.TestCase):
    """Sprint 1: Alembic migration upgrade/downgrade on a fresh SQLite file."""

    def _config(self) -> Config:
        config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        config.set_main_option("script_location", str(Path(__file__).resolve().parents[2] / "migrations"))
        return config

    def _migrated_url(self) -> str:
        return f"sqlite:///{MIGRATED_DB.as_posix()}"

    def _upgrade(self) -> None:
        os.environ["EDURAG_MIGRATION_DATABASE_URL"] = self._migrated_url()
        command.upgrade(self._config(), "head")

    def _downgrade_base(self) -> None:
        os.environ["EDURAG_MIGRATION_DATABASE_URL"] = self._migrated_url()
        try:
            command.downgrade(self._config(), "base")
        finally:
            os.environ.pop("EDURAG_MIGRATION_DATABASE_URL", None)

    def _table_names(self) -> set:
        connection = sqlite3.connect(MIGRATED_DB)
        names = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        connection.close()
        return names

    def test_upgrade_head_and_downgrade_base_on_fresh_sqlite(self):
        self._upgrade()
        table_names = self._table_names()
        for expected in ("users", "user_profiles", "sessions", "session_summaries", "memory_items", "alembic_version"):
            self.assertIn(expected, table_names)

        self._downgrade_base()
        table_names = self._table_names()
        for removed in ("users", "user_profiles", "sessions", "session_summaries", "memory_items"):
            self.assertNotIn(removed, table_names)

    def test_migrated_schema_columns_match_orm_metadata(self):
        self._upgrade()
        connection = sqlite3.connect(MIGRATED_DB)
        migrated = {
            table: {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
            for table in ("users", "user_profiles", "sessions", "session_summaries", "memory_items")
        }
        connection.close()

        for model in (UserModel, UserProfileModel, SessionModel, SessionSummaryModel, MemoryItemModel):
            table_name = model.__tablename__
            orm_columns = {column.key for column in model.__table__.columns}
            self.assertEqual(migrated[table_name], orm_columns, msg=f"columns differ for {table_name}")


class HybridRetrievalEvalTest(unittest.TestCase):
    """Sprint 2: BM25 + FAISS hybrid retrieval, RRF, rerank, citation check."""

    def _build_corpus(self):
        """Deterministic mini corpus for hybrid retrieval assertions."""
        return [
            {
                "chunk_id": "chunk_doc_a_0001",
                "document_id": "doc_a",
                "filename": "xen.txt",
                "page": None,
                "chunk_index": 1,
                "content": "虚拟化技术允许多个虚拟机共享同一台物理服务器的硬件资源。",
                "metadata": {"source": "xen.txt", "char_count": 24, "token_count": 10},
            },
            {
                "chunk_id": "chunk_doc_a_0002",
                "document_id": "doc_a",
                "filename": "xen.txt",
                "page": None,
                "chunk_index": 2,
                "content": "Kubernetes 用于容器编排，管理容器的调度、弹性伸缩与服务发现。",
                "metadata": {"source": "xen.txt", "char_count": 28, "token_count": 11},
            },
            {
                "chunk_id": "chunk_doc_b_0001",
                "document_id": "doc_b",
                "filename": "sdn.txt",
                "page": 3,
                "chunk_index": 1,
                "content": "软件定义网络 SDN 将控制平面与数据平面分离，实现网络集中管理。",
                "metadata": {"source": "sdn.txt", "char_count": 28, "token_count": 12},
            },
            {
                "chunk_id": "chunk_doc_b_0002",
                "document_id": "doc_b",
                "filename": "sdn.txt",
                "page": 4,
                "chunk_index": 2,
                "content": "网络功能虚拟化 NFV 通过通用服务器承载传统网络功能。",
                "metadata": {"source": "sdn.txt", "char_count": 25, "token_count": 10},
            },
            {
                "chunk_id": "chunk_doc_c_0001",
                "document_id": "doc_c",
                "filename": "faas.txt",
                "page": 2,
                "chunk_index": 1,
                "content": "云计算的按需自助服务允许用户无需人工干预即可开通计算资源。",
                "metadata": {"source": "faas.txt", "char_count": 27, "token_count": 12},
            },
        ]

    def test_bm25_lexical_top_finds_exact_terms(self):
        from rag.hybrid_store import BM25Index

        index = BM25Index()
        index.build(self._build_corpus())
        top = index.top("软件定义网络 SDN 控制平面", top_k=3)
        self.assertEqual(top[0]["chunk_id"], "chunk_doc_b_0001")

    def test_reciprocal_rank_fusion_interleaves_rankings(self):
        from rag.hybrid_store import reciprocal_rank_fusion

        fused = reciprocal_rank_fusion(
            ["b", "a", "c"],
            ["a", "c", "b"],
            top_k=3,
        )
        ids = [item[0] for item in fused]
        self.assertEqual(len(ids), 3)
        self.assertAlmostEqual(fused[0][1], (1 / 61) + (1 / 62), places=6)

    def test_hybrid_retriever_returns_contract_shaped_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            index_dir = Path(tmp)
            chunks = self._build_corpus()

            store = FaissVectorStore(embedding_provider=EmbeddingProvider(mode="mock"))
            store.build_index(chunks)
            store.save(index_dir)

            retriever = Retriever(index_dir=index_dir, embedding_provider=EmbeddingProvider(mode="mock"))
            retriever.load()
            retriever.set_bm25(load_or_build_bm25(index_dir))

            results = retriever.retrieve("SDN 控制平面是什么？", top_k=3)
            self.assertGreater(len(results), 0)
            self.assertLessEqual(len(results), 3)
            source = results[0]["source"]
            self.assertEqual(set(source.keys()), {"filename", "page", "chunk_index"})
            self.assertEqual(source["filename"], "sdn.txt")
            self.assertEqual(source["page"], 3)

    def test_citation_can_locate_source_chunk(self):
        from scripts.rag_eval import locate_source

        chunk = {"chunk_id": "chunk_doc_b_0001", "document_id": "doc_b"}
        document = {
            "document_id": "doc_b",
            "chunks": [self._build_corpus()[2]],
        }
        chunk["source"] = {"filename": "sdn.txt", "page": 3, "chunk_index": 1}
        self.assertTrue(locate_source(document, chunk))

        chunk["source"] = {"filename": "sdn.txt", "page": 3, "chunk_index": 99}
        self.assertFalse(locate_source(document, chunk))

    def test_eval_metrics_compute_recall_and_mrr(self):
        from scripts.rag_eval import evaluate_retrieval

        questions = [
            {"question_id": "q1", "relevant_chunk_ids": ["a"]},
            {"question_id": "q2", "relevant_chunk_ids": ["b"]},
        ]
        answers = [
            [{"chunk_id": "x1"}, {"chunk_id": "x2"}, {"chunk_id": "a"}],
            [{"chunk_id": "b"}],
        ]
        metrics = evaluate_retrieval(questions, answers, k=5)
        self.assertEqual(metrics["count"], 2)
        self.assertEqual(metrics["recall_at_k"], 1.0)
        self.assertEqual(metrics["mrr"], round((1 / 3 + 1) / 2, 4))

    def test_rebuild_persists_bm25_index_file(self):
        from rag.hybrid_store import BM25Index, _cached_bm25_path, save_bm25

        with tempfile.TemporaryDirectory() as tmp:
            index_dir = Path(tmp)
            chunks = self._build_corpus()
            store = FaissVectorStore(embedding_provider=EmbeddingProvider(mode="mock"))
            store.build_index(chunks)
            store.save(index_dir)

            bm25 = BM25Index()
            bm25.build(chunks)
            save_bm25(bm25, index_dir)
            self.assertTrue(_cached_bm25_path(index_dir).exists())


if __name__ == "__main__":
    unittest.main()
