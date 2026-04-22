import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.onboarding import OnboardingProgress


class OnboardingRepository:
    """Repository for onboarding progress records.

    All queries filter by user_id (project rule -- no exceptions).
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def upsert_step(
        self,
        user_id: uuid.UUID,
        step: str,
        data: dict | None = None,
    ) -> OnboardingProgress:
        """Upsert an onboarding step (idempotent). Sets completed_at on first completion."""
        now = datetime.now(timezone.utc)
        stmt = (
            pg_insert(OnboardingProgress)
            .values(
                user_id=user_id,
                step=step,
                data=data,
                completed_at=now,
            )
            .on_conflict_do_update(
                constraint="uq_onboarding_progress_user_step",
                set_={"data": data, "completed_at": now},
            )
            .returning(OnboardingProgress)
        )
        result = await self.db.execute(stmt)
        await self.db.flush()
        return result.scalar_one()

    async def get_completed_steps(self, user_id: uuid.UUID) -> list[str]:
        """Return all completed step names for a user."""
        result = await self.db.execute(
            select(OnboardingProgress.step).where(
                OnboardingProgress.user_id == user_id
            )
        )
        return list(result.scalars().all())
