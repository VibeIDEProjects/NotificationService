"""SQLite-shim для app.db.models.

Модели объявляют ``JSONB`` и ``PgUUID`` (PostgreSQL-only типы). Для
SQLite нужно подменить их на портативные ``TypeDecorator`` в
неймспейсе ``sqlalchemy.dialects.postgresql`` ДО импорта моделей.
``conftest.py`` делает это для pytest. Этот модуль — для ad-hoc
subprocess-вызовов (smoke-тесты, k8s jobs, которые случайно
используют SQLite).

Использование в subprocess:
    python -c "import app._sqlite_shim; import app.db.models; \
               from sqlalchemy.ext.asyncio import create_async_engine; \
               ..."
или, через хелпер:
    from app._sqlite_shim import init_sqlite_schema
    await init_sqlite_schema('sqlite+aiosqlite:////tmp/x.db')

На PostgreSQL это no-op — патчи заменяют атрибуты
``sqlalchemy.dialects.postgresql`` только если они ещё не настоящие
Postgres-типы.
"""

from __future__ import annotations

import uuid

import sqlalchemy.dialects.postgresql as _pg
from sqlalchemy import JSON, String, TypeDecorator


class _JSONB(TypeDecorator):
    """JSONB on Postgres, JSON on SQLite."""

    impl = JSON
    cache_ok = True


class _PgUUID(TypeDecorator):
    """PgUUID(as_uuid=True) on Postgres, String(36) on SQLite."""

    impl = String(36)
    cache_ok = True

    def __init__(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        kwargs.pop("as_uuid", None)
        super().__init__(*args, **kwargs)

    def process_bind_param(self, value, dialect):  # type: ignore[no-untyped-def]
        if value is None:
            return None
        return str(value)

    def process_result_value(self, value, dialect):  # type: ignore[no-untyped-def]
        if value is None:
            return None
        return uuid.UUID(str(value))


# Only rebind if we haven't already (e.g., conftest did it first).
if not hasattr(_pg.JSONB, "process_result_value") or not getattr(
    _pg.JSONB, "_sqlite_shim_applied", False
):
    _pg.JSONB = _JSONB  # type: ignore[assignment]
    _pg.UUID = _PgUUID  # type: ignore[assignment]
    _pg.JSONB._sqlite_shim_applied = True  # type: ignore[attr-defined]


async def init_sqlite_schema(database_url: str) -> None:
    """Создать все таблицы на указанном SQLite URL. Идемпотентно."""
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.db.models import Base

    eng = create_async_engine(database_url)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await eng.dispose()
