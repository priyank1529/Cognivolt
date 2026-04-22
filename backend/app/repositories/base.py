import uuid
from typing import Any, Generic, TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

from app.database import Base

ModelT = TypeVar("ModelT", bound=Base)  # type: ignore[type-arg]


class BaseRepository(Generic[ModelT]):
    """Generic repository providing low-level DB operations for a single ORM model.

    Subclasses MUST:
    - Set the `model` class attribute to the SQLAlchemy model type.
    - Add user_id filtering to EVERY query (project rule — no exceptions).
    - Expose user-scoped access via get_by_user_and_id, never via _get_by_pk.
    """

    model: type[ModelT]

    def __init__(self, session: AsyncSession) -> None:
        """Store the async session used for all DB operations in this request."""
        self.session = session

    async def _get_by_pk(self, record_id: uuid.UUID) -> ModelT | None:
        """Fetch a record by primary key with NO user scoping.

        Intentionally private — use get_by_user_and_id in subclasses for any
        user-owned resource. This method exists only for internal use cases
        such as UserRepository where ownership semantics differ.
        """
        return await self.session.get(self.model, record_id)

    async def create(self, **kwargs: Any) -> ModelT:
        """Insert a new record, flush to get DB-generated values, and return it.

        Uses flush() rather than commit() so the insert participates in the
        caller's transaction (the FastAPI dependency commits on success).
        refresh() reloads server-side defaults (id, created_at) into the instance.
        """
        instance = self.model(**kwargs)
        self.session.add(instance)
        await self.session.flush()   # writes INSERT; assigns DB-generated id
        await self.session.refresh(instance)  # reloads server-side defaults
        return instance
