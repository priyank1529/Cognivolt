import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    """Repository for User records.

    Users are not scoped to another user_id -- they are the top-level identity.
    All methods that look up a user by email also filter out soft-deleted accounts.
    """

    model = User

    def __init__(self, session: AsyncSession) -> None:
        """Initialise with the request-scoped async session."""
        super().__init__(session)

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        """Fetch an active user by primary key; returns None if not found or deleted."""
        result = await self.session.execute(
            select(User).where(User.id == user_id, User.deleted_at.is_(None))
        )
        return result.scalar_one_or_none()

    async def list_all(
        self, page: int = 1, page_size: int = 20
    ) -> tuple[list[User], int]:
        """Return a paginated list of all active (non-deleted) users and total count."""
        # Count
        count_result = await self.session.execute(
            select(func.count()).select_from(User).where(User.deleted_at.is_(None))
        )
        total = count_result.scalar_one()

        # Paginated results
        offset = (page - 1) * page_size
        result = await self.session.execute(
            select(User)
            .where(User.deleted_at.is_(None))
            .order_by(User.created_at.desc())
            .offset(offset)
            .limit(page_size)
        )
        users = list(result.scalars().all())
        return users, total

    async def get_by_email(self, email: str) -> User | None:
        """Fetch an active (non-deleted) user by email address."""
        result = await self.session.execute(
            select(User).where(User.email == email, User.deleted_at.is_(None))
        )
        return result.scalar_one_or_none()

    async def create(self, **kwargs: object) -> User:  # type: ignore[override]
        """Insert a new user record and return the persisted instance."""
        return await super().create(**kwargs)

    async def upsert(
        self, user_id: uuid.UUID, email: str
    ) -> tuple[User, bool]:
        """Get or create a user. Returns (user, created) tuple.

        If user already exists, returns (user, False).
        If user is new, creates and returns (user, True).
        """
        existing = await self.get_by_id(user_id)
        if existing is not None:
            return existing, False

        user = await self.create(id=user_id, email=email)
        return user, True

    async def update(self, user: User, data: dict) -> User:
        """Partial update of a user record.

        Enforces one-way guard on ``onboarded``: once True, cannot be set back to False.
        Sets ``onboarded_at`` automatically when ``onboarded`` transitions to True.
        """
        # One-way guard for onboarded
        if "onboarded" in data:
            if user.onboarded:
                # Already onboarded -- ignore any attempt to set it back to false
                data.pop("onboarded", None)
            elif data["onboarded"] is True:
                # Transitioning to onboarded -- set timestamp
                data["onboarded_at"] = datetime.now(UTC)

        for key, value in data.items():
            setattr(user, key, value)

        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def delete(self, user: User) -> None:
        """Hard delete a user record."""
        await self.session.delete(user)
        await self.session.flush()

    async def soft_delete(self, user_id: uuid.UUID) -> User | None:
        """Mark a user as deleted by setting deleted_at to now."""
        result = await self.session.execute(
            update(User)
            .where(User.id == user_id, User.deleted_at.is_(None))
            .values(deleted_at=datetime.now(UTC))
            .returning(User)
        )
        return result.scalar_one_or_none()

    async def suspend(self, user: User, reason: str | None = None) -> User:
        """Mark a user as suspended."""
        user.suspended = True
        user.suspended_at = datetime.now(UTC)
        user.suspension_reason = reason
        await self.session.flush()
        await self.session.refresh(user)
        return user
