from datetime import datetime

from pydantic import BaseModel


class NotionAuthResponse(BaseModel):
    """Response containing the Notion OAuth2 authorization URL.

    The frontend should redirect the user to auth_url to begin the OAuth flow.
    state is a CSRF token the frontend must echo back in the callback.
    """

    auth_url: str
    state: str


class NotionCallbackRequest(BaseModel):
    """Request body for exchanging an OAuth code for a Notion access token.

    code is the authorization code from Notion's redirect.
    state must match the state returned by /notion/auth-url.
    """

    code: str
    state: str


class NotionSyncRequest(BaseModel):
    """Request body for triggering a Notion database/page import.

    page_ids limits import to specific pages. If empty, all accessible pages
    are imported (up to 100 at a time, respecting 3 req/s rate limit).
    """

    page_ids: list[str] = []


class NotionSyncStatus(BaseModel):
    """Status of the most recent Notion import for the current user.

    status values: not_started | running | completed | failed
    imported_count is the number of content items created so far.
    error is populated only on failure.
    """

    status: str  # not_started | running | completed | failed
    imported_count: int = 0
    total_pages: int | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None
