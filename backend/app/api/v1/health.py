from fastapi import APIRouter
from sqlalchemy import text

from app.config import settings
from app.dependencies import DbSession
from app.schemas.common import StandardResponse

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=StandardResponse[dict],  # type: ignore[type-arg]
    summary="Health check with DB ping",
)
async def health_check(db: DbSession) -> StandardResponse[dict]:  # type: ignore[type-arg]
    """
    Returns service status and version.
    Performs a lightweight DB ping to detect connectivity issues.
    Returns status='degraded' (not 500) when DB is unreachable.
    """
    db_status = "ok"
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_status = "degraded"

    return StandardResponse(
        data={"status": "ok" if db_status == "ok" else "degraded", "version": settings.version, "db": db_status},
        message="Success",
    )
