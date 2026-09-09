"""Async document-processing runner (thread-pool backed).

Keeps the upload / rebuild endpoints non-blocking: parsing, chunking, embedding
and indexing run on a background thread while a ``tasks`` row reports progress.

A single worker serializes document processing so concurrent rebuilds never race
on the FAISS index. A Redis/Celery worker can replace this in-process executor
later without changing the ``tasks`` table contract.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Optional

from app.models import DocumentModel
from app.database import SessionLocal
from app.repositories import TaskRepository, new_id

_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="doc-worker")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def create_task(document_id: Optional[str], task_type: str = "document_processing") -> dict:
    task_id = new_id("task")
    now = _utc_now()
    TaskRepository().create(
        {
            "task_id": task_id,
            "document_id": document_id,
            "task_type": task_type,
            "status": "PENDING",
            "current_step": "PENDING",
            "progress": 0.0,
            "retry_count": 0,
            "created_at": now,
            "updated_at": now,
        }
    )
    return {"task_id": task_id, "document_id": document_id, "status": "PENDING"}


def process_document_task(task_id: str, document_id: str) -> None:
    """Run the document pipeline and update the task row through each stage."""
    from app.services.document_service import process_document

    repo = TaskRepository()

    def on_progress(step: str, progress: float) -> None:
        repo.update(
            task_id,
            {"status": step, "current_step": step, "progress": progress, "updated_at": _utc_now()},
        )

    try:
        result = process_document(document_id, on_progress=on_progress)
        repo.update(
            task_id,
            {
                "status": "COMPLETED",
                "current_step": "COMPLETED",
                "progress": 100.0,
                "result": json.dumps(result or {}, ensure_ascii=False),
                "updated_at": _utc_now(),
            },
        )
    except Exception as exc:
        repo.update(
            task_id,
            {
                "status": "FAILED",
                "current_step": "FAILED",
                "error": f"{exc.__class__.__name__}: {exc}",
                "updated_at": _utc_now(),
            },
        )
        with SessionLocal() as db:
            document = db.get(DocumentModel, document_id)
            if document is not None:
                document.status = "failed"
                db.commit()


def enqueue_document_processing(document_id: str) -> dict:
    """Mark the document ``processing``, create a task, and run it in the background."""
    with SessionLocal() as db:
        document = db.get(DocumentModel, document_id)
        if document is not None:
            document.status = "processing"
            db.commit()

    task = create_task(document_id)
    _EXECUTOR.submit(process_document_task, task["task_id"], document_id)
    return task
