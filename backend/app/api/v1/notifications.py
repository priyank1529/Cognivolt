import uuid

from fastapi import APIRouter, Depends, HTTPException, Query

from app.dependencies import CurrentUser, DbSession
from app.schemas.common import ListResponse, StandardResponse
from app.schemas.notification import BatchReadRequest, NotificationResponse, NotificationUpdate

router = APIRouter(tags=["notifications"])


@router.get("", response_model=ListResponse[NotificationResponse])
async def list_notifications(
    current_user: CurrentUser,
    db: DbSession,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    unread_only: bool = Query(False, description="Return only unread notifications"),
) -> ListResponse[NotificationResponse]:
    """List notifications for the current user, unread first.

    Unread notifications (read_at is null) appear before read ones.
    All results are strictly scoped to the authenticated user.

    Requires: Bearer JWT.
    Returns: Paginated list of notifications.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 5 (Resurface Engine)")


@router.get("/{notification_id}", response_model=StandardResponse[NotificationResponse])
async def get_notification(
    notification_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[NotificationResponse]:
    """Fetch a single notification by ID.

    Returns 404 if the notification does not exist.
    Returns 403 if the notification belongs to another user.

    Requires: Bearer JWT.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 5 (Resurface Engine)")


@router.patch("/{notification_id}", response_model=StandardResponse[NotificationResponse])
async def update_notification(
    notification_id: uuid.UUID,
    update: NotificationUpdate,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[NotificationResponse]:
    """Mark a notification as read, acted, or dismissed.

    Setting acted also implicitly marks as read.
    Timestamps (read_at, acted_at, dismissed_at) are set to now on first update.

    Requires: Bearer JWT.
    Returns: Updated notification.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 5 (Resurface Engine)")


@router.delete("/{notification_id}", response_model=StandardResponse[dict])
async def delete_notification(
    notification_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[dict]:
    """Delete a notification.

    Requires: Bearer JWT.
    Returns: 200 with empty data on success.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 5 (Resurface Engine)")


@router.post("/batch-read", response_model=StandardResponse[dict])
async def batch_mark_read(
    body: BatchReadRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[dict]:
    """Mark multiple notifications as read in a single request.

    Useful for "Mark all as read" actions in the notification centre.
    Only marks notifications belonging to the current user.

    Requires: Bearer JWT.
    Returns: 200 with count of notifications updated.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 5 (Resurface Engine)")
