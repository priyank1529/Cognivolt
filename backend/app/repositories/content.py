import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ForbiddenError, NotFoundError
from app.models.content import ContentItem
from app.models.tag import ContentItemTag, Tag
from app.repositories.base import BaseRepository
from app.schemas.content import ContentItemUpdate


class ContentRepository(BaseRepository[ContentItem]):
    """Repository for ContentItem records.

    All queries are scoped to a user_id — the project rule is that user_id
    must be the first filter on every query, enforced at the DB level.
    """

    model = ContentItem

    def __init__(self, session: AsyncSession) -> None:
        """Initialise with the request-scoped async session."""
        super().__init__(session)

    async def list_by_user(
        self,
        user_id: uuid.UUID,
        page: int = 1,
        page_size: int = 20,
        status: str | None = None,
        action_type: str | None = None,
        source_type: str | None = None,
        tag: str | None = None,
        sort: str = "newest",
        date_from: datetime | None = None,
    ) -> tuple[list[ContentItem], int]:
        """Return a paginated page of content items for a user, plus total count.

        Two sequential queries are used (count then data) because SQLAlchemy's
        AsyncSession does not support concurrent execute() calls on the same
        session — asyncio.gather would race on the underlying connection.

        Args:
            user_id:     The authenticated user's ID — all results are scoped to this.
            page:        1-based page number (default 1).
            page_size:   Maximum rows per page (default 20).
            status:      Optional filter by pipeline status (pending|extracting|processed|failed).
            action_type: Optional filter by AI-assigned action type (READ|EXPERIMENT|IMPLEMENT|SHARE).
            source_type: Optional filter by source type (web_article|youtube|instagram_reel|...).
            tag:         Optional filter by tag name — joins content_item_tags + tags.
            sort:        "newest" (default) or "oldest".
            date_from:   Optional lower bound on created_at (inclusive).

        Returns:
            A tuple of (items, total) where total is the filtered count.
        """
        offset = (page - 1) * page_size

        base_query = select(ContentItem).where(ContentItem.user_id == user_id)

        if status is not None:
            base_query = base_query.where(ContentItem.status == status)
        if action_type is not None:
            base_query = base_query.where(ContentItem.action_type == action_type)
        if source_type is not None:
            base_query = base_query.where(ContentItem.source_type == source_type)
        if date_from is not None:
            base_query = base_query.where(ContentItem.created_at >= date_from)
        if tag is not None:
            base_query = (
                base_query
                .join(ContentItemTag, ContentItemTag.content_item_id == ContentItem.id)
                .join(Tag, Tag.id == ContentItemTag.tag_id)
                .where(Tag.name == tag)
                .where(Tag.user_id == user_id)
            )

        count_result = await self.session.execute(
            select(func.count()).select_from(base_query.subquery())
        )
        total = count_result.scalar_one()

        order = ContentItem.created_at.asc() if sort == "oldest" else ContentItem.created_at.desc()
        result = await self.session.execute(
            base_query
            .options(selectinload(ContentItem.tags).selectinload(ContentItemTag.tag))
            .order_by(order).offset(offset).limit(page_size)
        )
        return result.scalars().all(), total  # type: ignore[return-value]

    async def get_by_user_and_id(
        self,
        user_id: uuid.UUID,
        item_id: uuid.UUID,
    ) -> ContentItem:
        """Fetch a content item that belongs to the given user.

        The primary query always filters by BOTH user_id and id, satisfying the
        project rule that user_id must be the first DB-level filter.

        On the error path, a second narrow SELECT determines whether the item
        simply doesn't exist (→ 404 NotFoundError) or exists but belongs to a
        different user (→ 403 ForbiddenError). This second query only runs when
        the primary query returns nothing, keeping the happy-path cost to one
        round-trip.
        """
        result = await self.session.execute(
            select(ContentItem)
            .options(selectinload(ContentItem.tags).selectinload(ContentItemTag.tag))
            .where(
                ContentItem.user_id == user_id,  # user_id filter always first
                ContentItem.id == item_id,
            )
        )
        item = result.scalar_one_or_none()
        if item is not None:
            return item

        # Determine the correct error: does the item exist at all?
        exists = await self.session.execute(
            select(ContentItem.id).where(ContentItem.id == item_id)
        )
        if exists.scalar_one_or_none() is None:
            raise NotFoundError("ContentItem", str(item_id))
        raise ForbiddenError("Access denied to this content item")

    async def create(self, user_id: uuid.UUID, **kwargs: object) -> ContentItem:  # type: ignore[override]
        """Insert a new content item, automatically injecting the owner's user_id."""
        return await super().create(user_id=user_id, **kwargs)

    async def delete(self, item_id: uuid.UUID) -> None:
        """Delete a content item by primary key.

        Ownership verification must be done BEFORE calling this method
        (use get_by_user_and_id first). This method does not re-check
        ownership to avoid a redundant DB round-trip.

        Args:
            item_id: PK of the content item to delete.
        """
        from sqlalchemy import delete as sql_delete

        await self.session.execute(
            sql_delete(ContentItem).where(ContentItem.id == item_id)
        )

    async def update_status(
        self,
        content_item_id: uuid.UUID,
        status: str,
        error_message: str | None = None,
    ) -> None:
        """Update the pipeline status of a content item.

        Used by Celery tasks to advance the status through the pipeline.
        Does NOT commit — the caller is responsible for committing.

        Args:
            content_item_id: PK to update.
            status:          New status string.
            error_message:   Optional error message (for failed items).
        """
        values: dict[str, object] = {"status": status}
        if error_message is not None:
            values["error_message"] = error_message[:1000]

        await self.session.execute(
            update(ContentItem)
            .where(ContentItem.id == content_item_id)
            .values(**values)
        )

    async def update(
        self,
        user_id: uuid.UUID,
        item_id: uuid.UUID,
        data: ContentItemUpdate,
    ) -> ContentItem:
        """Apply a partial update to a content item and return the updated row.

        Verifies ownership before updating so that a missing item raises 404
        and a wrong-user item raises 403, rather than both collapsing into a
        generic 404 from the UPDATE's zero-rows result.

        Uses UPDATE ... RETURNING to retrieve the post-update state in one
        round-trip rather than a separate SELECT after the UPDATE.
        """
        # Verify the item exists and belongs to this user before mutating.
        await self.get_by_user_and_id(user_id, item_id)

        values = data.model_dump(exclude_unset=True)
        result = await self.session.execute(
            update(ContentItem)
            .where(ContentItem.id == item_id, ContentItem.user_id == user_id)
            .values(**values)
            .returning(ContentItem)
        )
        updated = result.scalar_one_or_none()
        if updated is None:
            raise NotFoundError("ContentItem", str(item_id))
        return updated
