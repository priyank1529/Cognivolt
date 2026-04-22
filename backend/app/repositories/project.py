import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError
from app.models.project import Project
from app.repositories.base import BaseRepository
from app.schemas.project import ProjectUpdate


class ProjectRepository(BaseRepository[Project]):
    """Repository for Project records.

    All queries are scoped to a user_id — the project rule is that user_id
    must be the first filter on every query, enforced at the DB level.
    """

    model = Project

    def __init__(self, session: AsyncSession) -> None:
        """Initialise with the request-scoped async session."""
        super().__init__(session)

    async def list_by_user(
        self,
        user_id: uuid.UUID,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Project], int]:
        """Return a paginated page of projects for a user, plus total count.

        Args:
            user_id: The authenticated user's ID — all results are scoped to this.
            page: 1-based page number (default 1).
            page_size: Maximum rows per page (default 20).

        Returns:
            A tuple of (projects, total) where total is the unfiltered count.
        """
        offset = (page - 1) * page_size

        count_result = await self.session.execute(
            select(func.count()).select_from(Project).where(Project.user_id == user_id)
        )
        total = count_result.scalar_one()

        result = await self.session.execute(
            select(Project)
            .where(Project.user_id == user_id)
            .order_by(Project.created_at.desc())
            .offset(offset)
            .limit(page_size)
        )
        return result.scalars().all(), total  # type: ignore[return-value]

    async def get_by_user_and_id(
        self,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
    ) -> Project:
        """Fetch a project that belongs to the given user.

        The primary query always filters by BOTH user_id and id, satisfying the
        project rule that user_id must be the first DB-level filter.

        On the error path, a second narrow SELECT determines whether the project
        simply doesn't exist (→ 404 NotFoundError) or exists but belongs to a
        different user (→ 403 ForbiddenError). This second query only runs when
        the primary query returns nothing, keeping the happy-path cost to one
        round-trip.
        """
        result = await self.session.execute(
            select(Project).where(
                Project.user_id == user_id,  # user_id filter always first
                Project.id == project_id,
            )
        )
        project = result.scalar_one_or_none()
        if project is not None:
            return project

        # Determine the correct error: does the project exist at all?
        exists = await self.session.execute(
            select(Project.id).where(Project.id == project_id)
        )
        if exists.scalar_one_or_none() is None:
            raise NotFoundError("Project", str(project_id))
        raise ForbiddenError("Access denied to this project")

    async def create(self, user_id: uuid.UUID, **kwargs: object) -> Project:  # type: ignore[override]
        """Insert a new project, automatically injecting the owner's user_id."""
        return await super().create(user_id=user_id, **kwargs)

    async def update(
        self,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
        data: ProjectUpdate,
    ) -> Project:
        """Apply a partial update to a project and return the updated row.

        Verifies ownership before updating so that a missing project raises 404
        and a wrong-user project raises 403, rather than both collapsing into a
        generic 404 from the UPDATE's zero-rows result.

        Uses UPDATE ... RETURNING to retrieve the post-update state in one
        round-trip rather than a separate SELECT after the UPDATE.
        Never mutates the input data object — model_dump returns a new dict.
        """
        # Verify the project exists and belongs to this user before mutating.
        await self.get_by_user_and_id(user_id, project_id)

        values = data.model_dump(exclude_unset=True)
        result = await self.session.execute(
            update(Project)
            .where(Project.id == project_id, Project.user_id == user_id)
            .values(**values)
            .returning(Project)
        )
        updated = result.scalar_one_or_none()
        if updated is None:
            raise NotFoundError("Project", str(project_id))
        return updated
