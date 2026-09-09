"""Async task runner (Sprint 5).

The runner executes document processing on a background thread while a ``tasks``
row tracks progress, so uploads stay non-blocking. A Redis/Celery worker can
replace the in-process executor later without changing the task-table contract.
"""

from app.tasks.runner import create_task, enqueue_document_processing

__all__ = ["create_task", "enqueue_document_processing"]
