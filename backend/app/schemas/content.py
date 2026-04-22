import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator


class ContentItemCreate(BaseModel):
    """Request body for saving a new content item via URL capture.

    All fields are optional at creation time — the AI pipeline fills in
    summary, action_type, extraction_quality, and status asynchronously.
    url is required for URL capture; use POST /content/upload for files.
    """

    url: str | None = None
    title: str | None = None
    user_note: str | None = None
    tags: list[str] = []


class ContentItemUpdate(BaseModel):
    """Request body for updating a content item.

    Only the fields present in the request body are applied (exclude_unset=True
    in the repository). Fields not included are left unchanged.
    AI-generated fields (summary, action_type, etc.) cannot be updated via this schema.
    """

    title: str | None = None
    user_note: str | None = None
    action_taken: bool | None = None


class ContentItemResponse(BaseModel):
    """API response shape for a single content item.

    from_attributes=True allows construction from a SQLAlchemy ORM instance
    directly, without manually mapping fields.

    action_type values:        READ | EXPERIMENT | IMPLEMENT | SHARE (set by AI pipeline)
    extraction_quality values: full | partial | metadata_only
    source_type values:        web_article | youtube | instagram_reel | tiktok_video | etc.
    status values:             pending | extracting | normalising | summarising |
                               extracting_entities | classifying | embedding |
                               processed | failed
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    url: str | None
    title: str | None
    summary: str | None
    action_type: str | None
    extraction_quality: str | None
    source_type: str | None
    filename: str | None
    status: str
    action_taken: bool
    user_note: str | None
    error_message: str | None
    needs_chunking: bool
    node_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    tags: list[str] = []

    @field_validator("tags", mode="before")
    @classmethod
    def extract_tag_names(cls, v: Any) -> list[str]:
        """Unwrap ORM ContentItemTag relationships into plain tag name strings."""
        if not v:
            return []
        return [item.tag.name for item in v if item.tag is not None]
