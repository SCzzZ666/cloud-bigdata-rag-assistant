from typing import Optional

from fastapi import APIRouter, Query

from app.api.schemas import ApiResponse
from app.api.schemas.users import SessionCreateRequest, SessionUpdateRequest
from app.services.user_service import SessionService
from app.utils.responses import success_response

router = APIRouter(tags=["sessions"])
session_service = SessionService()


@router.post("/sessions", response_model=ApiResponse)
def create_session(request: SessionCreateRequest):
    return success_response(session_service.create_session(request))


@router.get("/sessions", response_model=ApiResponse)
def list_sessions(
    user_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    return success_response(
        session_service.list_sessions(user_id=user_id, limit=limit, offset=offset)
    )


@router.get("/sessions/{session_id}", response_model=ApiResponse)
def get_session(session_id: str):
    return success_response(session_service.get_session(session_id))


@router.patch("/sessions/{session_id}", response_model=ApiResponse)
def update_session(session_id: str, request: SessionUpdateRequest):
    return success_response(session_service.update_session(session_id, request))


@router.delete("/sessions/{session_id}", response_model=ApiResponse)
def delete_session(session_id: str):
    session_service.delete_session(session_id)
    return success_response({"session_id": session_id, "deleted": True}, "Session deleted successfully.")