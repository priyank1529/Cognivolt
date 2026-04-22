"""User profile endpoints — Phase 2.

Endpoints:
  GET    /api/v1/users/me            — get current user profile (404 if not created)
  POST   /api/v1/users/me            — create profile (idempotent)
  PATCH  /api/v1/users/me            — partial update
  DELETE /api/v1/users/me            — hard delete
  GET    /api/v1/users/me/providers   — auth providers from JWT
"""

import uuid

from fastapi import APIRouter, Response, status

from app.dependencies import DbSession, JwtPayload, StrictUser
from app.repositories.user import UserRepository
from app.schemas.common import StandardResponse
from app.schemas.user import ProvidersResponse, UserResponse, UserUpdate

router = APIRouter(tags=["users"])


@router.get(
    "/me",
    response_model=StandardResponse[UserResponse],
    responses={404: {"description": "User profile not found"}},
)
async def get_profile(
    current_user: StrictUser,
) -> StandardResponse[UserResponse]:
    """Return the authenticated user's profile. 404 if not yet created."""
    return StandardResponse(data=UserResponse.model_validate(current_user))


@router.post(
    "/me",
    response_model=StandardResponse[UserResponse],
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Profile already exists"}},
)
async def create_profile(
    payload: JwtPayload,
    db: DbSession,
    response: Response,
) -> StandardResponse[UserResponse]:
    """Create user profile on first call; return existing on subsequent calls."""
    user_id = uuid.UUID(payload["sub"])
    email = payload.get("email", "")

    repo = UserRepository(db)
    user, created = await repo.upsert(user_id=user_id, email=email)

    if not created:
        response.status_code = status.HTTP_200_OK

    return StandardResponse(
        data=UserResponse.model_validate(user),
        message="Profile created" if created else "Profile already exists",
    )


@router.patch(
    "/me",
    response_model=StandardResponse[UserResponse],
    responses={404: {"description": "User profile not found"}},
)
async def update_profile(
    body: UserUpdate,
    current_user: StrictUser,
    db: DbSession,
) -> StandardResponse[UserResponse]:
    """Partial update of the authenticated user's profile."""
    repo = UserRepository(db)
    update_data = body.model_dump(exclude_unset=True)
    user = await repo.update(current_user, update_data)
    return StandardResponse(data=UserResponse.model_validate(user))


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"description": "User profile not found"}},
)
async def delete_profile(
    current_user: StrictUser,
    db: DbSession,
) -> None:
    """Hard delete the authenticated user's profile."""
    repo = UserRepository(db)
    await repo.delete(current_user)


@router.get(
    "/me/providers",
    response_model=StandardResponse[ProvidersResponse],
)
async def get_providers(
    payload: JwtPayload,
) -> StandardResponse[ProvidersResponse]:
    """Return the list of auth providers from the JWT app_metadata."""
    app_metadata = payload.get("app_metadata", {})
    providers = app_metadata.get("providers", [])
    return StandardResponse(data=ProvidersResponse(providers=providers))
