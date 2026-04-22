"""
tests/test_agents/conftest.py
=============================
Override the root conftest's autouse DB fixtures for agent tests.
Agent tests are pure unit tests that mock all external dependencies
and never touch a database.
"""

import pytest
import pytest_asyncio


@pytest_asyncio.fixture(autouse=True)
async def cleanup_test_users():
    """No-op override — agent tests don't use the database."""
    yield


@pytest_asyncio.fixture
async def db_session():
    """No-op override — agent tests don't need a DB session."""
    yield None


@pytest_asyncio.fixture
async def test_engine():
    """No-op override — agent tests don't need a DB engine."""
    yield None
