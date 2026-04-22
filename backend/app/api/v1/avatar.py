"""Avatar upload endpoint -- Phase 3.

Endpoints:
  POST /api/v1/users/me/avatar  -- upload avatar image to Supabase Storage
"""

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.config import settings
from app.core.image import MAX_FILE_SIZE_BYTES, SUPPORTED_MIME_TYPES, resize_to_avatar
from app.dependencies import DbSession, StrictUser
from app.repositories.user import UserRepository
from app.schemas.common import StandardResponse

router = APIRouter(tags=["avatar"])


def _get_supabase_client():
    """Lazy-import and create Supabase client (avoids import at module level)."""
    from supabase import create_client

    return create_client(settings.supabase_url, settings.supabase_service_role_key)


@router.post("/me/avatar", response_model=StandardResponse[dict])
async def upload_avatar(
    current_user: StrictUser,
    db: DbSession,
    file: UploadFile = File(...),
) -> StandardResponse[dict]:
    """Upload an avatar image. Resizes to 400x400 JPEG and stores in Supabase."""
    # Validate content type
    if file.content_type not in SUPPORTED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail={"error": "unsupported_type", "supported": sorted(SUPPORTED_MIME_TYPES)},
        )

    # Read and validate size
    content = await file.read()
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail={"error": "file_too_large", "max_mb": 5},
        )

    # Resize to 400x400 JPEG
    avatar_bytes = resize_to_avatar(content)

    # Upload to Supabase Storage
    storage_path = f"avatars/{current_user.id}.jpg"
    supabase = _get_supabase_client()
    supabase.storage.from_("avatars").upload(
        path=storage_path,
        file=avatar_bytes,
        file_options={"content-type": "image/jpeg", "upsert": "true"},
    )

    # Build public URL and update DB
    avatar_url = (
        f"{settings.supabase_url}/storage/v1/object/public/avatars/{current_user.id}.jpg"
    )
    user_repo = UserRepository(db)
    await user_repo.update(current_user, {"avatar_url": avatar_url})

    return StandardResponse(data={"avatar_url": avatar_url})
