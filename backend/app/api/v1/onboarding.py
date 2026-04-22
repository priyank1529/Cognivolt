"""Onboarding step submission endpoint -- Phase 3.

Endpoints:
  POST /api/v1/users/me/onboarding  -- submit an onboarding step
"""

from typing import Any

import httpx
import structlog
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.config import settings
from app.dependencies import CurrentUser, DbSession, JwtPayload
from app.repositories.onboarding import OnboardingRepository
from app.repositories.user import UserRepository
from app.schemas.common import StandardResponse

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["onboarding"])

VALID_STEPS = {"profile", "interests", "complete"}


class OnboardingRequest(BaseModel):
    step: str
    data: dict[str, Any] | None = None


async def _mark_onboarded_in_supabase(user_id: str) -> None:
    """Call Supabase Admin API to set user_metadata.onboarded=true.

    This is required so the next JWT the user receives (after token refresh)
    carries onboarded=true, which the frontend middleware reads for routing.
    """
    url = f"{settings.supabase_url}/auth/v1/admin/users/{user_id}"
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient() as client:
        resp = await client.put(
            url,
            headers=headers,
            json={"user_metadata": {"onboarded": True}},
            timeout=10.0,
        )
        resp.raise_for_status()


@router.post("/me/onboarding", response_model=StandardResponse[dict])
async def submit_onboarding_step(
    request: OnboardingRequest,
    current_user: CurrentUser,
    payload: JwtPayload,
    db: DbSession,
) -> StandardResponse[dict]:
    """Submit an onboarding step. Idempotent -- safe to call multiple times."""
    if request.step not in VALID_STEPS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "invalid_step", "valid": sorted(VALID_STEPS)},
        )

    user_repo = UserRepository(db)
    onboarding_repo = OnboardingRepository(db)

    # Dispatch on step
    if request.step == "profile":
        if request.data and "display_name" in request.data:
            await user_repo.update(current_user, {"display_name": request.data["display_name"]})

    elif request.step == "interests":
        if request.data and "interests" in request.data:
            await user_repo.update(current_user, {"interests": request.data["interests"]})

    elif request.step == "complete":
        await user_repo.update(current_user, {"onboarded": True})
        if settings.supabase_url and settings.supabase_service_role_key:
            try:
                await _mark_onboarded_in_supabase(payload["sub"])
            except httpx.HTTPError as exc:
                logger.warning(
                    "supabase_onboarding_sync_failed",
                    user_id=payload["sub"],
                    error=str(exc),
                )

    # Upsert progress record (idempotent)
    await onboarding_repo.upsert_step(current_user.id, request.step, request.data)

    return StandardResponse(data={"step": request.step, "status": "completed"})
