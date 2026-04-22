"""Admin endpoints — all require service_role JWT."""

import uuid

from fastapi import APIRouter, Depends, HTTPException

from app.dependencies import DbSession, require_role
from app.repositories.user import UserRepository
from app.schemas.common import ListResponse, StandardResponse
from app.schemas.user import UserResponse

router = APIRouter(tags=["admin"])

AdminAuth = Depends(require_role("service_role"))


@router.get("/users", response_model=ListResponse[UserResponse])
async def list_users(
    db: DbSession,
    _: dict = AdminAuth,
    page: int = 1,
    page_size: int = 20,
) -> ListResponse[UserResponse]:
    """List all users (paginated). Requires service_role."""
    user_repo = UserRepository(db)
    users, total = await user_repo.list_all(page=page, page_size=page_size)
    return ListResponse(
        data=[UserResponse.model_validate(u) for u in users],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/users/{user_id}/suspend", response_model=StandardResponse[UserResponse])
async def suspend_user(
    user_id: uuid.UUID,
    db: DbSession,
    _: dict = AdminAuth,
    reason: str | None = None,
) -> StandardResponse[UserResponse]:
    """Suspend a user account. Requires service_role."""
    user_repo = UserRepository(db)
    user = await user_repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(404, detail={"error": "user_not_found"})
    user = await user_repo.suspend(user, reason)
    return StandardResponse(data=UserResponse.model_validate(user))
