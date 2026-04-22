import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID  # noqa: F401 — used in mapped_column
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class ContentItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """ORM model for a single captured content item.

    Lifecycle:
        pending → extracting → normalising → summarising
        → extracting_entities → classifying → embedding → processed
        (any stage can → failed)

    Ingestion columns (set by pipeline/normaliser.py):
        extracted_data    — Full CanonicalDocument JSON (JSONB)
        extraction_quality— "full" | "partial" | "metadata_only"
        source_type       — "web_article" | "youtube" | "instagram_reel" | etc.
        filename          — Original filename for file uploads
        error_message     — Human-readable failure reason (for failed items)
        needs_chunking    — True when word count > 10,000
    """

    __tablename__ = "content_items"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    # AI pipeline outputs
    action_type: Mapped[str | None] = mapped_column(
        String(32), nullable=True
    )  # READ/EXPERIMENT/IMPLEMENT/SHARE
    extraction_quality: Mapped[str | None] = mapped_column(
        String(32), nullable=True
    )  # full | partial | metadata_only

    # Pipeline status
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default=text("'pending'")
    )

    # User interaction
    action_taken: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))

    # Link to graph node — nullable FK (graph_nodes created in later phase)
    node_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )

    # ── Ingestion pipeline columns (added in ingestion phase) ───────────────

    # Full CanonicalDocument stored as JSONB after successful extraction
    extracted_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # Source type — set by router during extraction
    source_type: Mapped[str | None] = mapped_column(String(30), nullable=True)

    # Original filename for file uploads (None for URL captures)
    filename: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Human-readable error for failed items (never a raw stack trace)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # True when word count > 10,000 — triggers chunked summarisation in AI pipeline
    needs_chunking: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )

    # ── Relationships ───────────────────────────────────────────────────────

    # String refs resolved by SQLAlchemy registry; no import needed at definition time
    tags: Mapped[list["ContentItemTag"]] = relationship(
        "ContentItemTag", back_populates="content_item", cascade="all, delete-orphan"
    )
    node: Mapped["GraphNode | None"] = relationship(  # noqa: F821
        "GraphNode", back_populates="content_item", uselist=False
    )

    def __repr__(self) -> str:
        return (
            f"<ContentItem id={self.id} source={self.source_type!r} "
            f"status={self.status!r} title={self.title!r}>"
        )
