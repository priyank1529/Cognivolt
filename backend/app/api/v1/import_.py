from fastapi import APIRouter, Depends, HTTPException

from app.dependencies import CurrentUser, DbSession
from app.schemas.common import StandardResponse
from app.schemas.import_ import (
    NotionAuthResponse,
    NotionCallbackRequest,
    NotionSyncRequest,
    NotionSyncStatus,
)

router = APIRouter(tags=["import"])


@router.get("/notion/auth-url", response_model=StandardResponse[NotionAuthResponse])
async def get_notion_auth_url(
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[NotionAuthResponse]:
    """Generate a Notion OAuth2 authorization URL for the current user.

    The frontend should redirect the user to auth_url to begin the Notion OAuth flow.
    The returned state token must be echoed in the /notion/callback request for CSRF protection.

    Requires: Bearer JWT.
    Returns: Notion OAuth2 authorization URL + CSRF state token.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 6 (Onboarding)")


@router.post("/notion/callback", response_model=StandardResponse[dict])
async def notion_oauth_callback(
    body: NotionCallbackRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[dict]:
    """Exchange a Notion OAuth code for an access token and store it encrypted.

    The state parameter must match the value returned by /notion/auth-url.
    The access token is stored encrypted in the database and used for subsequent imports.

    Requires: Bearer JWT.
    Returns: 200 on success.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 6 (Onboarding)")


@router.post("/notion/sync", response_model=StandardResponse[dict])
async def trigger_notion_sync(
    body: NotionSyncRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[dict]:
    """Enqueue a Notion database import job for the current user.

    If page_ids is empty, all accessible pages are imported (up to 100 per run).
    The import respects Notion's 3 req/s rate limit via asyncio.sleep between batches.
    Import progress can be tracked via GET /notion/status.

    Requires: Bearer JWT + connected Notion account (from /notion/callback).
    Returns: 202 Accepted with task ID for status polling.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 6 (Onboarding)")


@router.get("/notion/status", response_model=StandardResponse[NotionSyncStatus])
async def get_notion_sync_status(
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[NotionSyncStatus]:
    """Get the status of the most recent Notion import for the current user.

    Status values: not_started | running | completed | failed
    Poll this endpoint to track import progress (imported_count / total_pages).

    Requires: Bearer JWT.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 6 (Onboarding)")
