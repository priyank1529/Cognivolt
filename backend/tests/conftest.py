from collections.abc import AsyncGenerator
from typing import AsyncIterator

import pytest
import pytest_asyncio
import structlog
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import async_session_factory
from app.dependencies import get_db
from app.main import app as fastapi_app

@pytest.fixture(autouse=True)
def configure_structlog_for_tests():
    """Configure structlog to write to stdout synchronously during tests.

    This enables capsys to capture log output reliably. Without this, structlog
    may use a cached logger bound before capsys patches sys.stdout, causing
    false positives in log-assertion tests.
    """
    structlog.configure(
        processors=[
            structlog.stdlib.add_log_level,
            structlog.processors.KeyValueRenderer(key_order=["event"]),
        ],
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )
    yield
    structlog.reset_defaults()


# UUIDs used in auth tests — cleaned up before and after each test run
_TEST_USER_IDS = [
    "550e8400-e29b-41d4-a716-446655440000",
    "660e8400-e29b-41d4-a716-446655440001",
    "770e8400-e29b-41d4-a716-446655440002",
]


@pytest.fixture(scope="session")
def _ensure_old_engine_disposed():
    """Dispose of the module-level engine to prevent event-loop issues."""
    import asyncio
    from app.database import engine as old_engine

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # No running loop at session start - that's fine
        pass
    else:
        # If there's a running loop at session start, we need to dispose the old engine
        # This prevents connection cleanup errors during tests
        try:
            old_engine.dispose()
        except Exception:
            pass
    return None


@pytest_asyncio.fixture
async def db_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    """Yields a plain async DB session for test assertions."""
    async_session = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with async_session() as session:
        yield session


@pytest_asyncio.fixture(autouse=True)
async def cleanup_test_users(db_session: AsyncSession) -> AsyncGenerator[None, None]:
    """Delete test users before and after each test for clean isolation."""
    from app.models.user import User

    await db_session.execute(delete(User).where(User.id.in_(_TEST_USER_IDS)))
    await db_session.commit()
    yield
    await db_session.execute(delete(User).where(User.id.in_(_TEST_USER_IDS)))
    await db_session.commit()


@pytest_asyncio.fixture(scope="function")
async def test_engine(_ensure_old_engine_disposed):
    """Creates a test-specific async engine bound to the test's event loop."""
    from app.config import settings

    engine = create_async_engine(
        settings.database_url,
        pool_pre_ping=True,
        echo=False,
        pool_size=1,
        max_overflow=0,
    )
    yield engine
    await engine.dispose()


@pytest.fixture
def app(test_engine):
    """FastAPI app with test database dependency override."""
    async_session = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with async_session() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    fastapi_app.dependency_overrides[get_db] = override_get_db
    yield fastapi_app
    fastapi_app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def client(app) -> AsyncGenerator[AsyncClient, None]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
