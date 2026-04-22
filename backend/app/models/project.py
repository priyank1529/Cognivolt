import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import ForeignKey, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class Project(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "projects"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default=text("'active'")
    )

    # 1536-dim embedding of project description — regenerated on description update
    # HNSW index created in a separate migration (pgvector requirement)
    description_embedding: Mapped[list[float] | None] = mapped_column(
        Vector(1536), nullable=True
    )

    def __repr__(self) -> str:
        return f"<Project id={self.id} name={self.name!r}>"
