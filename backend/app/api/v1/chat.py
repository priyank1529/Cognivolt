import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.dependencies import CurrentUser, DbSession
from app.schemas.common import ListResponse, StandardResponse
from app.schemas.conversation import (
    ConversationCreate,
    ConversationResponse,
    MessageResponse,
    SendMessageRequest,
)

router = APIRouter(tags=["chat"])


@router.post("", response_model=StandardResponse[ConversationResponse], status_code=201)
async def create_conversation(
    body: ConversationCreate,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[ConversationResponse]:
    """Start a new conversation, optionally scoped to a project.

    When project_id is set, RAG retrieval is filtered to project-associated
    nodes only and the project description is injected into the system prompt.
    The title is auto-generated from the first message (5 words max) if not provided.

    Requires: Bearer JWT.
    Returns: 201 Created with the new conversation.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 4 (Chat Interface)")


@router.get("", response_model=ListResponse[ConversationResponse])
async def list_conversations(
    current_user: CurrentUser,
    db: DbSession,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> ListResponse[ConversationResponse]:
    """List all conversations for the current user, sorted by last_active_at descending.

    Includes new_signal_count for each conversation to drive unread badges.
    All results are strictly scoped to the authenticated user.

    Requires: Bearer JWT.
    Returns: Paginated list of conversations (without messages).
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 4 (Chat Interface)")


@router.get("/{conversation_id}", response_model=StandardResponse[ConversationResponse])
async def get_conversation(
    conversation_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[ConversationResponse]:
    """Fetch a conversation with its full message history.

    Viewing a conversation resets new_signal_count to 0.
    Returns 404 if the conversation does not exist.
    Returns 403 if the conversation belongs to another user.

    Requires: Bearer JWT.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 4 (Chat Interface)")


@router.post("/{conversation_id}/messages", response_model=StandardResponse[MessageResponse])
async def send_message(
    conversation_id: uuid.UUID,
    body: SendMessageRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> StandardResponse[MessageResponse]:
    """Send a user message in a conversation and get the assistant's response.

    This endpoint returns the complete response (non-streaming). For streaming,
    use GET /{conversation_id}/stream instead.
    Content is limited to 2000 characters.

    Requires: Bearer JWT.
    Returns: The assistant's MessageResponse including action_suggestion and source_item_ids.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 4 (Chat Interface)")


@router.get("/{conversation_id}/stream")
async def stream_conversation(
    conversation_id: uuid.UUID,
    current_user: CurrentUser,
    db: DbSession,
    message: str = Query(..., max_length=2000),
) -> StreamingResponse:
    """Stream assistant response tokens over Server-Sent Events (SSE).

    Event types emitted:
        data: {"type": "token", "content": "..."}   — LLM token chunk
        data: {"type": "sources", "items": [...]}   — cited content items
        data: {"type": "action", "content": "..."}  — extracted ACTION block
        data: {"type": "done"}                       — stream complete

    The X-Accel-Buffering: no header is set to disable nginx response buffering.
    First token arrives under 1 second at p95.

    Requires: Bearer JWT (passed as query param token= for EventSource compatibility).
    Returns: text/event-stream response.
    """
    raise HTTPException(status_code=501, detail="Not implemented — Phase 4 (Chat Interface)")
