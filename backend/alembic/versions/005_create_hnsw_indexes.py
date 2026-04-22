"""create HNSW vector indexes

Revision ID: 005
Revises: 004
Create Date: 2026-03-17

NOTE: HNSW indexes MUST be in a separate migration from the table DDL.
pgvector requires the vector extension to be loaded and the column to exist
before it can create the index with vector_cosine_ops.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "005"
down_revision: str | None = "004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # HNSW index on projects.description_embedding (cosine similarity)
    # m=16 (connections per layer), ef_construction=64 (build-time quality)
    op.execute("""
        CREATE INDEX ix_projects_description_embedding_hnsw
        ON projects
        USING hnsw (description_embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_projects_description_embedding_hnsw")
