"""add ingestion columns to content_items

Adds the columns required by the ingestion pipeline (Phase 1):
  - extracted_data    JSONB   — full CanonicalDocument from extractors
  - source_type       VARCHAR — "web_article" | "youtube" | "instagram_reel" | etc.
  - filename          VARCHAR — original filename for file uploads
  - error_message     TEXT    — human-readable failure reason
  - needs_chunking    BOOLEAN — True when word count > 10,000

extraction_quality and raw_text already exist from migration 002.
status already exists from migration 002.

Revision ID: 009
Revises: 1f85b1ea4aa6
Create Date: 2026-03-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "009"
down_revision: str | None = "1f85b1ea4aa6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # extracted_data — full CanonicalDocument stored as JSONB
    op.add_column(
        "content_items",
        sa.Column("extracted_data", JSONB, nullable=True),
    )

    # source_type — "web_article" | "youtube" | "instagram_reel" | etc.
    op.add_column(
        "content_items",
        sa.Column("source_type", sa.String(length=30), nullable=True),
    )

    # filename — original filename for file uploads (None for URL captures)
    op.add_column(
        "content_items",
        sa.Column("filename", sa.String(length=255), nullable=True),
    )

    # error_message — human-readable failure reason for failed items
    op.add_column(
        "content_items",
        sa.Column("error_message", sa.Text, nullable=True),
    )

    # needs_chunking — True when word count > 10,000 words
    op.add_column(
        "content_items",
        sa.Column(
            "needs_chunking",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    # Index on source_type for filtered queries (e.g. "show all YouTube videos")
    op.create_index(
        "ix_content_items_source_type",
        "content_items",
        ["source_type"],
    )


def downgrade() -> None:
    op.drop_index("ix_content_items_source_type", table_name="content_items")
    op.drop_column("content_items", "needs_chunking")
    op.drop_column("content_items", "error_message")
    op.drop_column("content_items", "filename")
    op.drop_column("content_items", "source_type")
    op.drop_column("content_items", "extracted_data")
