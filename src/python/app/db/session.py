"""Фабрика async-сессий SQLAlchemy: engine + SessionLocal с учётом
особенностей SQLite in-memory (StaticPool) и файлового SQLite (NullPool)."""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool, StaticPool

from app.core.config import settings

# SQLite (in-memory or file-based) does not support pool_size / max_overflow
# — the driver uses StaticPool / NullPool automatically. On Postgres those
# parameters are required. Branch on the URL prefix so tests and prod both
# get the correct pool configuration.
_url = settings.database_url
_is_sqlite = _url.startswith("sqlite")

if _is_sqlite:
    # For in-memory SQLite we MUST use StaticPool so that every AsyncSession
    # in the process shares a single connection — otherwise each connection
    # is its own private database, and tables created in one session are
    # invisible in the next.
    _pool = StaticPool if ":memory:" in _url or _url.endswith(":memory:") else NullPool
    engine = create_async_engine(
        _url,
        poolclass=_pool,
        echo=False,
    )
else:
    engine = create_async_engine(
        _url,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
        echo=False,
    )

SessionLocal: async_sessionmaker[AsyncSession] = async_sessionmaker(
    engine, expire_on_commit=False, autoflush=False
)


async def session_scope() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
