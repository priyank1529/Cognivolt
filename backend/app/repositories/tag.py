import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tag import Tag
from app.repositories.base import BaseRepository


class TagRepository(BaseRepository[Tag]):
    model = Tag

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session)

    async def get_or_create(self, user_id: uuid.UUID, name: str) -> Tag:
        """Return an existing Tag for this user or create a new one.

        Normalises name to lowercase-stripped before lookup/insert.
        Uses an upsert so concurrent requests don't race on the unique constraint.
        """
        normalised = name.strip().lower()

        # Upsert — insert if absent, do nothing on conflict, then fetch
        stmt = (
            insert(Tag)
            .values(user_id=user_id, name=normalised)
            .on_conflict_do_nothing(constraint="uq_tags_user_name")
        )
        await self.session.execute(stmt)

        result = await self.session.execute(
            select(Tag).where(Tag.user_id == user_id, Tag.name == normalised)
        )
        return result.scalar_one()
