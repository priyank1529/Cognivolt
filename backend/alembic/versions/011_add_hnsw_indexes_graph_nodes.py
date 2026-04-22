"""add HNSW vector indexes to graph_nodes

HNSW indexes MUST be in a separate migration from the table DDL.
pgvector requires the vector extension to be loaded and the column to exist
before it can create the index with vector_cosine_ops.

Index parameters:
  m = 16              — max connections per layer (higher = better recall, more memory)
  ef_construction=64  — build-time beam width (higher = better quality, slower build)

These match the existing settings on projects.description_embedding (migration 005).

Revision ID: 011
Revises: 010
Create Date: 2026-03-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "011"
down_revision: str | None = "010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE INDEX ix_graph_nodes_content_embedding_hnsw
        ON graph_nodes
        USING hnsw (content_embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)
    op.execute("""
        CREATE INDEX ix_graph_nodes_intent_embedding_hnsw
        ON graph_nodes
        USING hnsw (intent_embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_graph_nodes_intent_embedding_hnsw")
    op.execute("DROP INDEX IF EXISTS ix_graph_nodes_content_embedding_hnsw")
