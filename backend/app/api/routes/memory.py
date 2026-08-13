from fastapi import APIRouter, Query

from app.api.schemas import ApiResponse
from app.api.schemas.memory import (
    MemoryItemCreateRequest,
    MemoryItemUpdateRequest,
    MemoryProfileUpdateRequest,
)
from app.services.memory_service import MemoryService
from app.utils.responses import success_response

router = APIRouter(tags=["memory"])
service = MemoryService()


def _list_payload(user_id: str, item_type: str | None, limit: int) -> dict:
    items = service.list_items(user_id, item_type=item_type, limit=limit)
    return {"items": items, "total": len(items), "limit": limit}


@router.get("/memory/items", response_model=ApiResponse)
def list_memory_items(user_id: str = Query(...), item_type: str | None = Query(default=None), limit: int = Query(default=50, ge=1, le=100)):
    return success_response(_list_payload(user_id, item_type, limit))


@router.post("/memory/items", response_model=ApiResponse)
def create_memory_item(request: MemoryItemCreateRequest):
    return success_response(service.create_item(request.user_id, request.content, request.item_type, request.sources))


@router.patch("/memory/items/{item_id}", response_model=ApiResponse)
def update_memory_item(item_id: str, request: MemoryItemUpdateRequest):
    return success_response(service.update_item(item_id, request.content))


@router.delete("/memory/items/{item_id}", response_model=ApiResponse)
def delete_memory_item(item_id: str):
    service.delete_item(item_id)
    return success_response({"memory_item_id": item_id, "deleted": True}, "Memory item deleted successfully.")


@router.get("/memory/profile/{user_id}", response_model=ApiResponse)
def get_memory_profile(user_id: str):
    return success_response(service.get_profile(user_id))


@router.patch("/memory/profile/{user_id}", response_model=ApiResponse)
def update_memory_profile(user_id: str, request: MemoryProfileUpdateRequest):
    return success_response(service.update_profile(user_id, request.preferences, request.memory_enabled))


@router.get("/memory/summaries/{session_id}", response_model=ApiResponse)
def get_memory_summary(session_id: str):
    return success_response({"session_id": session_id, "summary": service.get_session_summary(session_id)})