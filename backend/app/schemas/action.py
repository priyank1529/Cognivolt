import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ActionCreate(BaseModel):
    """Request body for creating an action.

    Actions can be created from a chat suggestion (conversation_id set) or
    directly from a content item (content_item_id set). At least one should
    be provided for meaningful context.
    description is the human-readable action text (e.g. "Run a RAG experiment...").
    """

    description: str
    content_item_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None


class ActionUpdate(BaseModel):
    """Request body for updating an action.

    status values: pending | completed
    Only status can be updated — description is immutable after creation.
    """

    status: str | None = None  # pending | completed


class ActionResponse(BaseModel):
    """API response shape for a single action.

    status values: pending | completed
    completed_at is set when status transitions to completed.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    content_item_id: uuid.UUID | None
    conversation_id: uuid.UUID | None
    description: str
    status: str  # pending | completed
    created_at: datetime
    completed_at: datetime | None
