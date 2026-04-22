import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationUpdate(BaseModel):
    """Request body for updating a notification's read/acted/dismissed state.

    Exactly one of read, acted, or dismissed should be set to True per request.
    Setting acted also implicitly marks as read.
    """

    read: bool | None = None
    acted: bool | None = None
    dismissed: bool | None = None


class NotificationResponse(BaseModel):
    """API response shape for a single notification.

    type values: resurface (similarity match) | digest (weekly digest item)
    related_content_ids are the content items that triggered this notification.
    read_at / acted_at / dismissed_at are null until the user interacts.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    type: str  # resurface | digest
    title: str
    body: str
    related_content_ids: list[uuid.UUID] = []
    read_at: datetime | None
    acted_at: datetime | None
    dismissed_at: datetime | None
    created_at: datetime


class BatchReadRequest(BaseModel):
    """Request body for marking multiple notifications as read at once."""

    notification_ids: list[uuid.UUID]
