import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class GraphNode(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """AI-enriched representation of a content item in the knowledge graph.

    Created by the Phase 2 AI pipeline after extraction and normalisation are
    complete. Stores LLM-derived metadata (summary, entities, action_type) and
    vector embeddings used for semantic search and graph edge creation.

    Lifecycle: populated by create_graph_node Celery task after embedding stage.
    """

    __tablename__ = "graph_nodes"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    content_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("content_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # AI pipeline outputs
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    entities: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    action_type: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # Vector embeddings — HNSW indexes created in migration 011
    content_embedding: Mapped[list[float] | None] = mapped_column(Vector(1536), nullable=True)
    intent_embedding: Mapped[list[float] | None] = mapped_column(Vector(768), nullable=True)

    # Relationships
    content_item: Mapped["ContentItem"] = relationship(  # noqa: F821
        "ContentItem", back_populates="node"
    )

    def __repr__(self) -> str:
        return (
            f"<GraphNode id={self.id} action_type={self.action_type!r} "
            f"content_item_id={self.content_item_id}>"
        )
