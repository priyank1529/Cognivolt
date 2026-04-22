import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ConversationCreate(BaseModel):
    """Request body for starting a new conversation.

    project_id optionally scopes the conversation to a project — RAG retrieval
    will then be filtered to project-associated nodes only.
    title is auto-generated from the first message if not provided.
    """

    title: str | None = None
    project_id: uuid.UUID | None = None


class MessageResponse(BaseModel):
    """API response shape for a single chat message.

    role values: user | assistant
    action_suggestion is the extracted ACTION block from the assistant response.
    source_item_ids are the content items cited in the assistant response.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str  # user | assistant
    content: str
    action_suggestion: str | None
    source_item_ids: list[uuid.UUID] = []
    created_at: datetime


class ConversationResponse(BaseModel):
    """API response shape for a conversation.

    new_signal_count tracks how many new saves match this conversation since
    it was last viewed — drives the signal badge in the conversation list.
    messages is only populated on single-conversation GET requests.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    project_id: uuid.UUID | None
    title: str | None
    new_signal_count: int = 0
    messages: list[MessageResponse] = []
    last_active_at: datetime | None
    created_at: datetime


class SendMessageRequest(BaseModel):
    """Request body for sending a message in a conversation.

    content is the user's message text (max 2000 chars enforced by the endpoint).
    """

    content: str
