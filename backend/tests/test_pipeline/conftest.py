"""
tests/test_pipeline/conftest.py — Pipeline Test Configuration
==============================================================
Provides real database session for orchestrator integration tests.

For pure unit tests (extractor mocking, normaliser logic), the root conftest's
AsyncMock db_session stub is still used via autouse.

For orchestrator integration tests (test_orchestrator.py), we need a real
async DB session so that Celery tasks can actually persist to PostgreSQL.
"""

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from unittest.mock import patch

from tests.conftest import db_session as _root_db_session  # noqa: F401 — re-exported for pytest discovery


@pytest.fixture(autouse=True)
def patch_orchestrator_engine():
    """Patch the production async engine to use NullPool for orchestrator tests.

    The orchestrator's _run_async() creates a fresh event loop per call (to avoid
    nesting inside pytest-asyncio's running loop). asyncpg connections are
    event-loop-bound: a connection created in Loop A cannot be reused in Loop B.
    Without this patch, the default connection pool returns Loop A's connection to
    Loop B's call, raising 'Future attached to a different loop'.

    NullPool disables connection caching — each _run_async call opens and closes a
    fresh connection within its own event loop, eliminating cross-loop contamination.
    """
    from app import database
    from app.config import settings

    null_pool_engine = create_async_engine(
        settings.database_url,
        poolclass=NullPool,
    )
    null_pool_factory = async_sessionmaker(null_pool_engine, expire_on_commit=False)

    with patch.object(database, "async_session_factory", null_pool_factory):
        yield
