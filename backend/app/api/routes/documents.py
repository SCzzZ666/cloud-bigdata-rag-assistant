from pathlib import Path

from fastapi import APIRouter, File, UploadFile

from app.api.schemas import ApiResponse
from app.repositories.task_repository import TaskRepository, task_to_dict
from app.services.document_service import (
    create_uploaded_document,
    delete_document,
    enqueue_document_processing,
    list_documents,
    rebuild_document,
)
from app.utils.responses import failure_response, success_response

router = APIRouter(tags=["documents"])

ALLOWED_UPLOAD_SUFFIXES = {".pdf", ".docx", ".txt"}


@router.post("/upload", response_model=ApiResponse)
async def upload_document(file: UploadFile = File(...)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_UPLOAD_SUFFIXES:
        return failure_response(
            "Unsupported file type. Allowed types: PDF, DOCX, TXT.",
            "UPLOAD_FILE_TYPE_UNSUPPORTED",
        )

    content = await file.read()
    if not content:
        return failure_response("Uploaded file is empty.", "UPLOAD_FILE_EMPTY")

    document = create_uploaded_document(file.filename or "unknown", len(content), suffix[1:], content=content)
    return success_response(document)


@router.get("/documents", response_model=ApiResponse)
def get_documents():
    return success_response(list_documents())


@router.delete("/documents/{document_id}", response_model=ApiResponse)
def remove_document(document_id: str):
    try:
        deleted = delete_document(document_id)
    except Exception as exc:
        return failure_response(f"Document delete failed: {exc.__class__.__name__}", "DOCUMENT_DELETE_FAILED")
    if not deleted:
        return failure_response("Document not found.", "DOCUMENT_NOT_FOUND")
    return success_response(
        {"document_id": document_id, "deleted": True},
        "Document deleted successfully.",
    )


@router.post("/documents/{document_id}/rebuild", response_model=ApiResponse)
def rebuild_document_index(document_id: str):
    try:
        rebuilt = rebuild_document(document_id)
    except Exception as exc:
        return failure_response(str(exc), "DOCUMENT_PROCESSING_FAILED")
    if rebuilt is None:
        return failure_response("Document not found.", "DOCUMENT_NOT_FOUND")
    return success_response(rebuilt)


@router.post("/documents/{document_id}/process", response_model=ApiResponse)
def process_document_async(document_id: str):
    """Enqueue async document processing and return a task id for polling."""
    try:
        task = enqueue_document_processing(document_id)
    except Exception as exc:
        return failure_response(f"Document processing enqueue failed: {exc.__class__.__name__}", "DOCUMENT_PROCESSING_FAILED")
    return success_response(task)


@router.get("/tasks/{task_id}", response_model=ApiResponse)
def get_task_status(task_id: str):
    task = TaskRepository().get_task(task_id)
    if task is None:
        return failure_response("Task not found.", "TASK_NOT_FOUND")
    return success_response(task_to_dict(task))
