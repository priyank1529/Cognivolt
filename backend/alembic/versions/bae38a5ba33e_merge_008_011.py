"""merge_008_011

Revision ID: bae38a5ba33e
Revises: 008, 011
Create Date: 2026-04-01 18:05:10.980221

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'bae38a5ba33e'
down_revision: str | None = ('008', '011')
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
