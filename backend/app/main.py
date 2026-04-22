import logging
import uuid as _uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import structlog

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.api.v1.actions import router as actions_router
from app.api.v1.admin import router as admin_router
from app.api.v1.auth import router as auth_router
from app.api.v1.avatar import router as avatar_router
from app.api.v1.chat import router as chat_router
from app.api.v1.content import router as content_router
from app.api.v1.graph import router as graph_router
from app.api.v1.health import router as health_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.onboarding import router as onboarding_router
from app.api.v1.projects import router as projects_router
from app.api.v1.users import router as users_router
from app.api.v1.webhooks import router as webhooks_router
from app.config import settings
from app.core.exceptions import register_exception_handlers

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)

structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.add_log_level,
        structlog.processors.JSONRenderer(),
    ],
    logger_factory=structlog.PrintLoggerFactory(),
)


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Adds X-Request-ID to every response.

    If the client sends X-Request-ID, echo it back. Otherwise generate a new UUID4.
    """

    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        request_id = request.headers.get("X-Request-ID", str(_uuid.uuid4()))
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Startup and shutdown lifecycle. Code before yield runs on startup."""
    logger.info("Starting CogniVault API v%s [%s]", settings.version, settings.environment)

    # Warm JWKS cache on startup — non-fatal if it fails
    try:
        from app.core.security import _get_jwks
        await _get_jwks()
        logger.info("JWKS cache warmed successfully")
    except Exception as e:
        logger.warning("JWKS warm-up failed (will retry on first request): %s", e)

    yield
    logger.info("Shutting down CogniVault API")


app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    lifespan=lifespan,
    docs_url="/docs" if settings.is_development else None,
    redoc_url="/redoc" if settings.is_development else None,
)

app.add_middleware(RequestIDMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)

app.include_router(admin_router, prefix="/api/v1/admin")
app.include_router(auth_router, prefix="/api/v1/auth")
app.include_router(users_router, prefix="/api/v1/users")
app.include_router(onboarding_router, prefix="/api/v1/users")
app.include_router(avatar_router, prefix="/api/v1/users")
app.include_router(webhooks_router, prefix="/api/v1/webhooks")
app.include_router(content_router, prefix="/api/v1/content")
app.include_router(graph_router, prefix="/api/v1/graph")
app.include_router(projects_router, prefix="/api/v1/projects")
app.include_router(chat_router, prefix="/api/v1/chat")
app.include_router(actions_router, prefix="/api/v1/actions")
app.include_router(notifications_router, prefix="/api/v1/notifications")
app.include_router(health_router)
