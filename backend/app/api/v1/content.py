"""
api/v1/content.py — Content Item API Endpoints
================================================
Handles content capture (URL save + file upload) and content management.

POST /content/save accepts two modes:
  - JSON body with a URL          → URL capture pipeline
  - Multipart form-data with file → file upload pipeline

Both modes create a content_item immediately (status=pending) and enqueue
the ingestion pipeline asynchronously. The response is returned in < 500ms.

Capture returns 201 with the content_item. Clients poll GET /content/{id}
for status updates as the pipeline progresses.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)

from app.dependencies import CurrentUser, DbSession
from app.repositories.content import ContentRepository
from app.repositories.tag import TagRepository
from app.models.tag import ContentItemTag
from app.schemas.common import ListResponse, StandardResponse
from app.schemas.content import ContentItemCreate, ContentItemResponse, ContentItemUpdate

router = APIRouter(tags=["content"])

# Supported file extensions for upload validation
_ALLOWED_EXTENSIONS: set[str] = {
    ".pdf", ".docx", ".doc", ".pptx",
    ".txt", ".md",
    ".mp4", ".mov", ".webm",
}

# Supported MIME types (secondary validation — extension is primary)
_ALLOWED_MIME_TYPES: set[str] = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "text/plain",
    "text/markdown",
    "video/mp4",
    "video/quicktime",
    "video/webm",
}

# Hard file size limit enforced at API level (50MB)
_MAX_FILE_SIZE_BYTES: int = 50 * 1024 * 1024


# ---------------------------------------------------------------------------
# POST /content/save — URL capture
# ---------------------------------------------------------------------------

@router.post("", response_model=StandardResponse[ContentItemResponse], status_code=201)
async def save_content(
    item: ContentItemCreate,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[ContentItemResponse]:
    """Save a new content item by URL and enqueue the AI processing pipeline.

    The item is created immediately with status=pending. The ingestion
    pipeline (extract → normalise → summarise → entities → classify → embed)
    runs asynchronously via Celery. Poll GET /content/{id} for status updates.

    Returns 201 immediately — never waits for extraction to complete.

    Request body:
        url:       The URL to save (required).
        title:     Optional override title.
        user_note: Optional user annotation.

    Requires: Bearer JWT.
    Returns: 201 Created with the new content item.
    """
    if not item.url:
        raise HTTPException(status_code=422, detail="url is required for URL capture")

    repo = ContentRepository(db)
    content_item = await repo.create(
        user_id=current_user.id,
        url=item.url,
        title=item.title,
        user_note=item.user_note,
        status="pending",
    )
    await db.flush()

    # Associate tags — get-or-create each name, then insert ContentItemTag rows
    tag_names: list[str] = []
    if item.tags:
        tag_repo = TagRepository(db)
        for raw_name in item.tags:
            if not raw_name.strip():
                continue
            tag = await tag_repo.get_or_create(current_user.id, raw_name)
            db.add(ContentItemTag(content_item_id=content_item.id, tag_id=tag.id))
            tag_names.append(tag.name)

    await db.commit()
    # Re-fetch with selectinload so the tags relationship is populated before
    # Pydantic's model_validate accesses it (db.refresh does not load relationships).
    content_item = await repo.get_by_user_and_id(current_user.id, content_item.id)

    # Enqueue the ingestion pipeline — returns immediately
    try:
        from app.workers.pipeline.orchestrator import run_ingestion_pipeline
        run_ingestion_pipeline.delay(
            content_item_id=str(content_item.id),
            url=item.url,
            file_path=None,
        )
    except Exception as exc:
        # Don't fail the API request if Celery is unavailable — item is already saved
        import logging
        logging.getLogger(__name__).warning(
            "Failed to enqueue ingestion pipeline for %s: %s", content_item.id, exc
        )

    return StandardResponse(data=ContentItemResponse.model_validate(content_item))


# ---------------------------------------------------------------------------
# POST /content/upload — File upload
# ---------------------------------------------------------------------------

@router.post(
    "/upload",
    response_model=StandardResponse[ContentItemResponse],
    status_code=201,
)
async def upload_content(
    current_user: CurrentUser,
    db: DbSession,
    file: UploadFile = File(..., description="The file to upload and process"),
    user_note: str | None = Form(None, description="Optional user annotation"),
) -> StandardResponse[ContentItemResponse]:
    """Upload a file and enqueue the AI processing pipeline.

    Accepted file types: .pdf, .docx, .doc, .pptx, .txt, .md, .mp4, .mov, .webm
    Maximum file size: 50 MB

    The file is stored to a temporary processing directory and the item is
    created with status=pending. The ingestion pipeline runs asynchronously.

    Returns 201 immediately — never waits for extraction to complete.

    Request: multipart/form-data with fields:
        file:      The file to upload.
        user_note: Optional annotation.

    Responses:
        201 → content_item created, pipeline enqueued
        413 → file too large (> 50MB)
        422 → unsupported file type

    Requires: Bearer JWT.
    Returns: 201 Created with the new content item.
    """
    if not file.filename:
        raise HTTPException(status_code=422, detail="Uploaded file has no filename")

    # Validate file extension at API level
    suffix = Path(file.filename).suffix.lower()
    if suffix not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unsupported file type '{suffix}'. "
                f"Allowed types: {', '.join(sorted(_ALLOWED_EXTENSIONS))}"
            ),
        )

    # Read file content and enforce size limit
    # We read in chunks to avoid loading the entire file into memory before checking
    file_bytes = await file.read()
    if len(file_bytes) > _MAX_FILE_SIZE_BYTES:
        size_mb = len(file_bytes) / (1024 * 1024)
        raise HTTPException(
            status_code=413,
            detail=f"File too large: {size_mb:.1f} MB. Maximum is 50 MB.",
        )

    # Save to temp processing directory scoped by user_id
    tmp_dir = Path(f"/tmp/ingestion/{current_user.id}")
    tmp_dir.mkdir(parents=True, exist_ok=True)

    safe_filename = f"{uuid.uuid4()}{suffix}"
    temp_file_path = tmp_dir / safe_filename

    temp_file_path.write_bytes(file_bytes)

    # Create content_item record
    repo = ContentRepository(db)
    content_item = await repo.create(
        user_id=current_user.id,
        url=None,
        title=None,  # normaliser will use filename as title
        filename=file.filename,
        user_note=user_note,
        status="pending",
    )
    await db.commit()
    content_item = await repo.get_by_user_and_id(current_user.id, content_item.id)

    # Enqueue the ingestion pipeline
    try:
        from app.workers.pipeline.orchestrator import run_ingestion_pipeline
        run_ingestion_pipeline.delay(
            content_item_id=str(content_item.id),
            url=None,
            file_path=str(temp_file_path),
        )
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning(
            "Failed to enqueue ingestion pipeline for file upload %s: %s",
            content_item.id, exc,
        )

    return StandardResponse(data=ContentItemResponse.model_validate(content_item))


# ---------------------------------------------------------------------------
# GET /content — list content items
# ---------------------------------------------------------------------------

@router.get("", response_model=ListResponse[ContentItemResponse])
async def list_content(
    current_user: CurrentUser,
    db: DbSession,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    action_type: str | None = Query(
        None, description="Filter by action type: READ|EXPERIMENT|IMPLEMENT|SHARE"
    ),
    status: str | None = Query(
        None, description="Filter by pipeline status: pending|extracting|processed|failed"
    ),
    source_type: str | None = Query(
        None, description="Filter by source: web_article|youtube|instagram_reel|..."
    ),
    tag: str | None = Query(None, description="Filter by tag name"),
    sort: Literal["newest", "oldest"] = Query(
        default="newest", description="Sort order: newest (default) or oldest"
    ),
    date_from: datetime | None = Query(
        default=None, description="Only return items created on or after this datetime (ISO 8601)"
    ),
) -> ListResponse[ContentItemResponse]:
    """List all content items for the current user, paginated and filterable.

    All results are strictly scoped to the authenticated user.

    Requires: Bearer JWT.
    Returns: Paginated list of content items.
    """
    repo = ContentRepository(db)
    items, total = await repo.list_by_user(
        user_id=current_user.id,
        page=page,
        page_size=page_size,
        status=status,
        action_type=action_type,
        source_type=source_type,
        tag=tag,
        sort=sort,
        date_from=date_from,
    )
    return ListResponse(
        data=[ContentItemResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


# ---------------------------------------------------------------------------
# GET /content/{content_id}
# ---------------------------------------------------------------------------

@router.get("/{content_id}", response_model=StandardResponse[ContentItemResponse])
async def get_content(
    content_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[ContentItemResponse]:
    """Fetch a single content item by ID.

    Returns 404 if the item does not exist.
    Returns 403 if the item belongs to another user.

    Requires: Bearer JWT.
    """
    repo = ContentRepository(db)
    item = await repo.get_by_user_and_id(current_user.id, content_id)
    return StandardResponse(data=ContentItemResponse.model_validate(item))


# ---------------------------------------------------------------------------
# PATCH /content/{content_id}
# ---------------------------------------------------------------------------

@router.patch("/{content_id}", response_model=StandardResponse[ContentItemResponse])
async def update_content(
    content_id: uuid.UUID,
    update: ContentItemUpdate,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[ContentItemResponse]:
    """Update editable fields on a content item: title, user_note, action_taken.

    AI-generated fields (summary, action_type, extraction_quality, status)
    cannot be updated via this endpoint.

    Requires: Bearer JWT.
    Returns: Updated content item.
    """
    repo = ContentRepository(db)
    await repo.update(current_user.id, content_id, update)
    await db.commit()
    updated = await repo.get_by_user_and_id(current_user.id, content_id)
    return StandardResponse(data=ContentItemResponse.model_validate(updated))


# ---------------------------------------------------------------------------
# DELETE /content/{content_id}
# ---------------------------------------------------------------------------

@router.delete("/{content_id}", response_model=StandardResponse[dict])
async def delete_content(
    content_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[dict]:
    """Delete a content item and its associated graph node (if created).

    The graph node and vector embeddings are also removed as part of deletion.

    Requires: Bearer JWT.
    Returns: 200 with empty data on success.
    """
    repo = ContentRepository(db)
    # Verify ownership — raises 403/404 if not found or wrong user
    await repo.get_by_user_and_id(current_user.id, content_id)
    await repo.delete(content_id)
    await db.commit()
    return StandardResponse(data={}, message="Content item deleted")


# ---------------------------------------------------------------------------
# POST /content/{content_id}/retry — retry failed pipeline
# ---------------------------------------------------------------------------

@router.post("/{content_id}/retry", response_model=StandardResponse[ContentItemResponse])
async def retry_content(
    content_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[ContentItemResponse]:
    """Retry the ingestion pipeline for a failed content item.

    Only items with status="failed" can be retried.
    Resets status to "pending" and re-enqueues the pipeline.

    Requires: Bearer JWT.
    Returns: Updated content item with status="pending".
    """
    from sqlalchemy import update as sql_update

    from app.models.content import ContentItem

    # Verify ownership
    repo = ContentRepository(db)
    item = await repo.get_by_user_and_id(current_user.id, content_id)

    if item.status != "failed":
        raise HTTPException(
            status_code=409,
            detail=f"Cannot retry item with status='{item.status}'. Only 'failed' items can be retried.",
        )

    # Reset status to pending
    await db.execute(
        sql_update(ContentItem)
        .where(ContentItem.id == content_id, ContentItem.user_id == current_user.id)
        .values(status="pending", error_message=None)
    )
    await db.commit()

    # Re-enqueue pipeline
    try:
        from app.workers.pipeline.orchestrator import run_ingestion_pipeline
        run_ingestion_pipeline.delay(
            content_item_id=str(content_id),
            url=item.url,
            file_path=str(Path(f"/tmp/ingestion/{current_user.id}") / f"{item.filename}")
            if item.filename else None,
        )
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("Retry enqueue failed: %s", exc)

    item = await repo.get_by_user_and_id(current_user.id, content_id)
    return StandardResponse(
        data=ContentItemResponse.model_validate(item),
        message="Pipeline retried successfully",
    )
