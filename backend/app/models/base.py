import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class UUIDPrimaryKeyMixin:
    """Provides a UUID primary key generated server-side by PostgreSQL's gen_random_uuid().

    Use as a mixin on every ORM model that needs a UUID PK — avoids repeating
    the column definition across all table classes.
    """

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )


class TimestampMixin:
    """Provides created_at and updated_at audit columns with server-side defaults.

    - created_at: set once by PostgreSQL's now() on INSERT, never changes.
    - updated_at: set on INSERT via server_default; updated on every ORM-level
      UPDATE via the onupdate callable. Uses timezone-aware datetimes to stay
      consistent with the DateTime(timezone=True) column type.
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        # lambda returns a tz-aware datetime — datetime.utcnow() is deprecated
        # since Python 3.12 and returns a naive datetime, which mismatches the
        # timezone=True column type.
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )


__all__ = ["Base", "UUIDPrimaryKeyMixin", "TimestampMixin"]
