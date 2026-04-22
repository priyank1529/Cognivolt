from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.config import settings

# Module-level async engine — created once at import time, shared across the app.
# pool_size + max_overflow control the connection pool ceiling.
# pool_pre_ping tests connections before use to handle idle-timeout disconnects.
# echo=True in development logs all SQL to stdout for debugging.
engine = create_async_engine(
    settings.database_url,
    pool_size=20,
    max_overflow=10,
    pool_pre_ping=True,
    echo=settings.is_development,
)

# Session factory — call async_session_factory() to get a new AsyncSession.
# expire_on_commit=False: after commit(), ORM attributes remain accessible
# without triggering an implicit lazy-load (which would fail in async context).
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

# NullPool engine + factory for Celery workers.
# Celery tasks use _run_async() which creates a new event loop per call.
# asyncpg connections are event-loop-bound: a connection opened in loop A
# cannot be reused in loop B. NullPool disables connection caching so every
# _run_async() call opens and closes its own fresh connection, eliminating
# cross-loop contamination entirely.
_worker_engine = create_async_engine(
    settings.database_url,
    poolclass=NullPool,
)

worker_session_factory = async_sessionmaker(
    _worker_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """Declarative base class for all SQLAlchemy ORM models.

    Import this Base in app/models/base.py mixins and all model files so that
    Alembic's autogenerate can discover every table via Base.metadata.
    """
