"""Auth routes — P1-T4-S3.

Endpoints:
  GET /api/v1/auth/me           — returns the profile of the authenticated user (required auth).
  GET /api/v1/auth/me/optional  — returns user profile or null (optional auth).
  GET /api/v1/auth/admin-check  — requires service_role JWT (role-based access).

The get_current_user dependency (via CurrentUser) handles JWT validation
and user lookup; route handlers receive a ready User object.
"""

from fastapi import APIRouter, Depends

from app.dependencies import CurrentUser, JwtPayload, OptionalUser, require_role
from app.schemas.common import StandardResponse
from app.schemas.user import UserResponse

router = APIRouter(tags=["auth"])


@router.get(
    "/me",
    response_model=StandardResponse[UserResponse],
    summary="Get current user profile",
    description=(
        "Returns the profile of the currently authenticated user. "
        "Requires a valid Supabase JWT in the Authorization header."
    ),
    responses={
        401: {"description": "Token missing, expired, or invalid"},
        403: {"description": "No Authorization header or account deleted"},
    },
)
async def get_me(current_user: CurrentUser) -> StandardResponse[UserResponse]:
    return StandardResponse(data=UserResponse.model_validate(current_user))


@router.get(
    "/me/optional",
    response_model=StandardResponse[UserResponse | None],
    summary="Get current user profile (optional auth)",
    description=(
        "Returns the profile of the authenticated user, or null data if no token. "
        "Useful for pages that show different content for logged-in vs anonymous users."
    ),
)
async def get_me_optional(current_user: OptionalUser) -> StandardResponse[UserResponse | None]:
    if current_user is None:
        return StandardResponse(data=None, message="Not authenticated")
    return StandardResponse(data=UserResponse.model_validate(current_user))


@router.get(
    "/admin-check",
    dependencies=[Depends(require_role("service_role"))],
    summary="Admin-only endpoint",
    description="Requires a JWT with role=service_role. Returns 403 for other roles.",
    responses={
        403: {"description": "Insufficient role"},
    },
)
async def admin_check() -> StandardResponse[dict]:
    return StandardResponse(data={"admin": True}, message="Admin access granted")


@router.get(
    "/verify",
    response_model=StandardResponse[dict],
    summary="Verify JWT token",
    description="Returns JWT claims without hitting the database.",
    responses={401: {"description": "Token missing, expired, or invalid"}},
)
async def verify_token(payload: JwtPayload) -> StandardResponse[dict]:
    """Returns JWT claims without hitting the database."""
    return StandardResponse(data=payload, message="Token valid")
