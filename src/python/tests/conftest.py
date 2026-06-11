"""Pytest-фикстуры: in-memory engine, in-memory broker, in-memory idempotency.

Дефолтная фикстура ``engine`` использует SQLite in-memory. Модели
объявляют колонки ``JSONB`` и ``PgUUID`` (PostgreSQL-only типы), так
что до импорта ``app.db.models`` мы подменяем
``sqlalchemy.dialects.postgresql.JSONB`` и ``.UUID`` на
``TypeDecorator``-обёртки. Это позволяет ``Base.metadata.create_all``
работать на SQLite без правки моделей.

Фикстура ``engine`` также перенаправляет ``app.db.session.engine`` /
``SessionLocal`` на in-memory engine и перезагружает модули, которые
захватили ``SessionLocal`` при импорте, чтобы продовый
``NotificationService`` писал в ту же БД, из которой читает тест.
"""

from __future__ import annotations

import os

# Force in-memory SQLite and disable Redis-dependent code paths BEFORE
# the first import of app.* so that ``settings`` picks the right URLs.
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("NOTIFICATIONS_BROKER", "kafka")

# Make PostgreSQL-only types portable on SQLite for the test DB.
import uuid  # noqa: E402
import sqlalchemy.dialects.postgresql as _pg  # noqa: E402
from sqlalchemy import JSON, String, TypeDecorator  # noqa: E402


class _JSONB(TypeDecorator):
    """JSONB on Postgres, JSON on SQLite."""

    impl = JSON
    cache_ok = True


class _PgUUID(TypeDecorator):
    """PgUUID(as_uuid=True) on Postgres, String(36) on SQLite.

    Хранит UUID в виде строки CHAR(36) на SQLite; на Postgres вернётся
    PgUUID с поддержкой нативного типа. process_bind_param / process_result_value
    делают прозрачную конвертацию UUID <-> str.
    """

    impl = String(36)
    cache_ok = True

    def __init__(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        kwargs.pop("as_uuid", None)
        super().__init__(*args, **kwargs)

    def process_bind_param(self, value, dialect):  # type: ignore[no-untyped-def]
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return str(value)
        return str(value)

    def process_result_value(self, value, dialect):  # type: ignore[no-untyped-def]
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return value
        return uuid.UUID(str(value))


_pg.JSONB = _JSONB
_pg.UUID = _PgUUID

from collections.abc import AsyncIterator  # noqa: E402

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from sqlalchemy import delete  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core import dependencies as _deps  # noqa: E402
from app.services.channels import channel_registry as _registry  # noqa: E402
from app.services.channels.base_channel import BaseChannel  # noqa: E402
from app.services.providers.mock_sms_provider import MockSmsProvider  # noqa: E402
from app.db import session as _db_session  # noqa: E402
from app.db.models import (  # noqa: E402
    Base,
    IdempotencyKey,
    Notification,
    NotificationStatusHistory,
    Outbox,
    Recipient,
)

from tests.support.in_memory_broker import InMemoryBroker  # noqa: E402
from tests.support.in_memory_idempotency import InMemoryIdempotencyStore  # noqa: E402

RECIPIENT_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")


@pytest_asyncio.fixture
async def engine():
    eng = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
    )
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Re-point the production SessionLocal at the test engine so that
    # ``NotificationService`` writes to the same in-memory DB.
    _db_session.engine = eng
    _db_session.SessionLocal = async_sessionmaker(
        eng, expire_on_commit=False, autoflush=False
    )

    # Reload modules that captured SessionLocal at import time so they
    # pick up the test-bound session factory.
    import importlib

    for _mod_name in (
        "app.services.notification_service",
        "app.workers.notification_consumer",
    ):
        try:
            importlib.import_module(_mod_name)
            importlib.reload(importlib.import_module(_mod_name))
        except Exception:  # noqa: BLE001
            pass

    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def session(engine) -> AsyncIterator[AsyncSession]:
    # IT-8: expire_on_commit=True (стандарт SQLAlchemy) чтобы объекты в
    # identity map подтягивали свежее состояние после commit-ов в
    # других сессиях (cancel(), dispatch() и т.п.).
    Session = async_sessionmaker(engine, expire_on_commit=True)
    async with Session() as s:
        yield s


@pytest_asyncio.fixture
async def seed_recipient(engine) -> AsyncIterator[None]:
    """FK notifications.recipient_id -> recipients.id требует существующую запись.

    Очищаем все таблицы, чтобы тесты были изолированы. Используем
    ``async_sessionmaker(engine)`` напрямую, а не production ``SessionLocal``:
    в момент импорта conftest ``SessionLocal`` указывает на production engine,
    а к моменту выполнения фикстуры engine уже перепривязан.
    """
    TestSession = async_sessionmaker(engine, expire_on_commit=False)
    async with TestSession() as session:
        async with session.begin():
            await session.execute(delete(NotificationStatusHistory))
            await session.execute(delete(Outbox))
            await session.execute(delete(Notification))
            await session.execute(delete(IdempotencyKey))
            await session.execute(delete(Recipient))
            session.add(
                Recipient(
                    id=RECIPIENT_ID,
                    phone="+1234567890",
                    email="recipient@example.com",
                    preferences={},
                    timezone="UTC",
                )
            )
    yield


@pytest.fixture
def in_memory_idempotency() -> InMemoryIdempotencyStore:
    store = InMemoryIdempotencyStore()
    # The production ``idempotency_store`` is ``lru_cache``-d; clear it
    # BEFORE the replacement so the original callable's cache is wiped.
    try:
        _deps.idempotency_store.cache_clear()
    except AttributeError:
        pass
    # Also clear the wrapping ``idempotency_service`` factory if it has a
    # cached instance built on top of the OLD store.
    try:
        _deps.idempotency_service.cache_clear()
    except AttributeError:
        pass
    _deps.idempotency_store = lambda: store  # type: ignore[assignment]
    # ``engine``-фикстура уже перезагрузила ``notification_service`` (там
    # ``from app.core.dependencies import idempotency_store`` держит
    # старую ссылку). Перезагрузим ещё раз, чтобы подхватилась lambda.
    import importlib
    for _mod_name in (
        "app.services.notification_service",
        "app.workers.notification_consumer",
    ):
        try:
            importlib.reload(importlib.import_module(_mod_name))
        except Exception:  # noqa: BLE001
            pass
    yield store
    try:
        _deps.idempotency_store.cache_clear()
    except AttributeError:
        pass
    try:
        _deps.idempotency_service.cache_clear()
    except AttributeError:
        pass


@pytest.fixture
def in_memory_broker() -> InMemoryBroker:
    broker = InMemoryBroker()
    _deps.broker = lambda: broker  # type: ignore[assignment]
    from app.services.brokers import broker_factory

    # ``BrokerFactory.make()`` создаёт инстанс заново через
    # ``cls._registry[name]()`` — кэша нет, чистить нечего.
    # Просто перерегистрируем kafka/rabbitmq на наш in-memory stub.
    broker_factory.BrokerFactory.register("kafka", lambda: broker)
    broker_factory.BrokerFactory.register("rabbitmq", lambda: broker)
    yield broker
    broker.reset()


@pytest.fixture
def configured_sms_channel() -> BaseChannel:
    """Установить BaseChannel, который всегда успешен (без ошибок провайдера)."""
    _registry.ChannelRegistry._channels = {
        "sms": BaseChannel(providers=[MockSmsProvider(latency_ms=0, error_rate=0.0)], name="sms"),
        "email": BaseChannel(
            providers=[MockSmsProvider(latency_ms=0, error_rate=0.0)], name="email"
        ),
    }
    yield _registry.ChannelRegistry._channels["sms"]
    _registry.ChannelRegistry._channels = None


@pytest.fixture
def failing_sms_channel() -> BaseChannel:
    """Установить BaseChannel, провайдер которого всегда падает с ProviderException."""
    from app.domain.errors import ProviderException
    from app.domain.notification import Notification

    class _AlwaysFailingProvider:
        def name(self) -> str:
            return "failing_test"

        async def send(self, notification: Notification) -> str:
            raise ProviderException("forced failure for test")

    _registry.ChannelRegistry._channels = {
        "sms": BaseChannel(providers=[_AlwaysFailingProvider()], name="sms"),
    }
    yield _registry.ChannelRegistry._channels["sms"]
    _registry.ChannelRegistry._channels = None
