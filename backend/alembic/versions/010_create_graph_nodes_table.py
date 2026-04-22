"""create graph_nodes table

Stores AI-enriched representations of content items:
  - summary       — 50-80 word factual summary (Phase 2 agent output)
  - entities      — JSONB with 5 categories (concepts, tools, people, orgs, topics)
  - action_type   — READ | EXPERIMENT | IMPLEMENT | SHARE (classifier output)
  - content_embedding  — 1536-dim embedding for semantic search (text-embedding-3-small)
  - intent_embedding   — 768-dim embedding for intent/action-type similarity

HNSW vector indexes are created in the next migration (011) because pgvector
requires the table to exist before the index can reference its vector columns.

Revision ID: 010
Revises: 009
Create Date: 2026-03-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "010"
down_revision: str | None = "009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "graph_nodes",
        sa.Column(
            "id",
            sa.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "user_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "content_item_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("content_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("summary", sa.Text, nullable=True),
        sa.Column("entities", JSONB, nullable=True),
        sa.Column("action_type", sa.String(32), nullable=True),
        # vector columns — dimensions declared via raw DDL after table creation
        # (pgvector's Vector type is not available in alembic autogenerate)
        sa.Column("content_embedding", sa.Text, nullable=True),  # placeholder, replaced below
        sa.Column("intent_embedding", sa.Text, nullable=True),   # placeholder, replaced below
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )

    # Replace placeholder TEXT columns with proper vector columns.
    # pgvector's vector type is not natively supported by SQLAlchemy's DDL
    # generation, so we use raw ALTER TABLE statements.
    op.execute("ALTER TABLE graph_nodes DROP COLUMN content_embedding")
    op.execute("ALTER TABLE graph_nodes DROP COLUMN intent_embedding")
    op.execute("ALTER TABLE graph_nodes ADD COLUMN content_embedding vector(1536)")
    op.execute("ALTER TABLE graph_nodes ADD COLUMN intent_embedding vector(768)")

    op.create_index("ix_graph_nodes_user_id", "graph_nodes", ["user_id"])
    op.create_index("ix_graph_nodes_content_item_id", "graph_nodes", ["content_item_id"])


def downgrade() -> None:
    op.drop_index("ix_graph_nodes_content_item_id", table_name="graph_nodes")
    op.drop_index("ix_graph_nodes_user_id", table_name="graph_nodes")
    op.drop_table("graph_nodes")
