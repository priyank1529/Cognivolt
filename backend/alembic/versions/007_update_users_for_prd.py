"""Update users table to match PRD schema.

Changes:
- Rename name -> display_name
- Rename tier -> plan
- Drop onboarding_step
- Drop onboarding_completed
- Add onboarded (bool, default false)
- Add onboarded_at (timestamptz, nullable)
- Add avatar_url (text, nullable)
- Add suspended (bool, default false)
- Add suspended_at (timestamptz, nullable)
- Add suspended_until (timestamptz, nullable)
- Add suspension_reason (text, nullable)
- Add interests (ARRAY of text, default {})

Revision ID: 007
Revises: 1f85b1ea4aa6
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "007"
down_revision: str | None = "1f85b1ea4aa6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Rename columns
    op.alter_column("users", "name", new_column_name="display_name")
    op.alter_column("users", "tier", new_column_name="plan")

    # Drop old onboarding columns
    op.drop_column("users", "onboarding_step")
    op.drop_column("users", "onboarding_completed")

    # Add new columns
    op.add_column(
        "users",
        sa.Column("onboarded", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.add_column(
        "users",
        sa.Column("onboarded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("avatar_url", sa.Text(), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("suspended", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.add_column(
        "users",
        sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("suspended_until", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("suspension_reason", sa.Text(), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column(
            "interests",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default="{}",
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "interests")
    op.drop_column("users", "suspension_reason")
    op.drop_column("users", "suspended_until")
    op.drop_column("users", "suspended_at")
    op.drop_column("users", "suspended")
    op.drop_column("users", "avatar_url")
    op.drop_column("users", "onboarded_at")
    op.drop_column("users", "onboarded")

    op.add_column(
        "users",
        sa.Column(
            "onboarding_completed",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
    )
    op.add_column(
        "users",
        sa.Column("onboarding_step", sa.Integer(), nullable=False, server_default="0"),
    )
    op.alter_column("users", "plan", new_column_name="tier")
    op.alter_column("users", "display_name", new_column_name="name")
