from fastapi import APIRouter, Query

from app.api.schemas import ApiResponse
from app.api.schemas.users import UserCreateRequest, UserUpdateRequest
from app.services.user_service import UserService
from app.utils.responses import success_response

router = APIRouter(tags=["users"])
user_service = UserService()


@router.post("/users", response_model=ApiResponse)
def create_user(request: UserCreateRequest):
    return success_response(user_service.create_user(request))


@router.get("/users", response_model=ApiResponse)
def list_users(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    return success_response(user_service.list_users(limit=limit, offset=offset))


@router.get("/users/{user_id}", response_model=ApiResponse)
def get_user(user_id: str):
    return success_response(user_service.get_user(user_id))


@router.patch("/users/{user_id}", response_model=ApiResponse)
def update_user(user_id: str, request: UserUpdateRequest):
    return success_response(user_service.update_user(user_id, request))


@router.delete("/users/{user_id}", response_model=ApiResponse)
def delete_user(user_id: str):
    user_service.delete_user(user_id)
    return success_response({"user_id": user_id, "deleted": True}, "User deleted successfully.")