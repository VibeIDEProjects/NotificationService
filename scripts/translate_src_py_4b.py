"""Перевод комментариев: core/ + main.py. Партия 4b."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "python" / "app"


def write(rel: str, content: str) -> None:
    p = SRC / rel
    p.write_text(content, encoding="utf-8")
    print(f"OK: {p.relative_to(ROOT)} ({p.stat().st_size} B)")


# --- app/core/config.py ---
write("core/config.py", '''"""Настройки приложения, загружаемые из ENV / .env файла."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "NotificationService"
    app_env: Literal["local", "dev", "staging", "prod"] = "local"
    app_port: int = 8080
    log_level: str = "info"
    log_format: Literal["json", "text"] = "json"

    db_host: str = "postgres"
    db_port: int = 5432
    db_name: str = "notifications"
    db_user: str = "notifications"
    db_password: str = "notifications"
    database_url: str = Field(
        default="postgresql+asyncpg://notifications:notifications@postgres:5432/notifications"
    )

    redis_host: str = "redis"
    redis_port: int = 6379
    redis_password: str = ""
    redis_db: int = 0

    kafka_brokers: str = "kafka:9092"
    kafka_client_id: str = "notification-service"
    kafka_consumer_group: str = "notification-service"
    kafka_security_protocol: str = "PLAINTEXT"
    kafka_sasl_username: str = ""
    kafka_sasl_password: str = ""

    rabbitmq_host: str = "rabbitmq"
    rabbitmq_port: int = 5672
    rabbitmq_user: str = "notifications"
    rabbitmq_password: str = "notifications"
    rabbitmq_vhost: str = "/"
    rabbitmq_exchange: str = "notifications"
    rabbitmq_dlx: str = "notifications.dlx"

    notifications_broker: Literal["kafka", "rabbitmq"] = "kafka"
    notifications_channels: str = "sms,email"
    notifications_sms_providers: str = "mock_sms"
    notifications_email_providers: str = "mock_email"
    notifications_push_providers: str = "mock_push"
    notifications_templates_enabled: bool = False

    notifications_default_priority: Literal["transactional", "critical", "marketing"] = "marketing"
    notifications_topic_prefix: str = "notifications"
    notifications_transactional_parallel: int = 8
    notifications_critical_parallel: int = 4
    notifications_marketing_parallel: int = 2

    notifications_retry_max_attempts: int = 5
    notifications_retry_base_delay_ms: int = 500
    notifications_retry_max_delay_ms: int = 60_000
    notifications_dlq_topic: str = "notifications.dlq"

    notifications_idempotency_ttl: int = 86_400
    notifications_idempotency_key_required: bool = False
    notifications_dedup_window_sec: int = 300

    notifications_rate_limit_enabled: bool = True
    notifications_rate_limit_recipient_per_min: int = 10
    notifications_rate_limit_provider_per_sec: int = 100

    notifications_metrics_enabled: bool = True
    notifications_metrics_port: int = 9090

    mock_sms_latency_ms: int = 50
    mock_sms_error_rate: float = 0.0
    mock_email_latency_ms: int = 80
    mock_email_error_rate: float = 0.0

    @property
    def channel_list(self) -> list[str]:
        return [c.strip() for c in self.notifications_channels.split(",") if c.strip()]

    @property
    def sms_provider_chain(self) -> list[str]:
        return [p.strip() for p in self.notifications_sms_providers.split(",") if p.strip()]

    @property
    def email_provider_chain(self) -> list[str]:
        return [p.strip() for p in self.notifications_email_providers.split(",") if p.strip()]

    @property
    def push_provider_chain(self) -> list[str]:
        return [p.strip() for p in self.notifications_push_providers.split(",") if p.strip()]

    @property
    def kafka_brokers_list(self) -> list[str]:
        return [b.strip() for b in self.kafka_brokers.split(",") if b.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
''')


# --- app/core/dependencies.py ---
write("core/dependencies.py", '''"""DI / фабрики зависимостей."""

from __future__ import annotations

from functools import lru_cache

from app.contracts.idempotency_store import IdempotencyStore
from app.contracts.message_broker import MessageBroker
from app.contracts.priority_resolver import PriorityResolver
from app.contracts.provider import Provider
from app.contracts.rate_limiter import RateLimiter
from app.contracts.retry_policy import RetryPolicy
from app.core.config import settings
from app.services.brokers.broker_factory import BrokerFactory
from app.services.idempotency_service import RedisIdempotencyStore
from app.services.priority_resolver import DefaultPriorityResolver
from app.services.rate_limiter import RedisRateLimiter
from app.services.retry_policy import ExponentialBackoffRetryPolicy


def get_provider(channel: str, name: str) -> Provider:
    """Резолвит провайдера по паре (channel, name).

    Чтобы добавить новый провайдер, расширьте диспетчер ниже.
    """
    if channel == "sms" and name == "mock_sms":
        from app.services.providers.mock_sms_provider import MockSmsProvider
        return MockSmsProvider()
    if channel == "email" and name == "mock_email":
        from app.services.providers.mock_email_provider import MockEmailProvider
        return MockEmailProvider()
    raise ValueError(f"Unknown provider: {channel}.{name}")


_provider_cache: dict[tuple[str, str], Provider] = {}


def provider(channel: str, name: str) -> Provider:
    key = (channel, name)
    if key not in _provider_cache:
        _provider_cache[key] = get_provider(channel, name)
    return _provider_cache[key]


@lru_cache(maxsize=1)
def idempotency_store() -> IdempotencyStore:
    return RedisIdempotencyStore()


@lru_cache(maxsize=1)
def rate_limiter() -> RateLimiter:
    return RedisRateLimiter()


@lru_cache(maxsize=1)
def retry_policy() -> RetryPolicy:
    return ExponentialBackoffRetryPolicy(
        max_attempts=settings.notifications_retry_max_attempts,
        base_delay_ms=settings.notifications_retry_base_delay_ms,
        max_delay_ms=settings.notifications_retry_max_delay_ms,
    )


@lru_cache(maxsize=1)
def priority_resolver() -> PriorityResolver:
    return DefaultPriorityResolver()


def broker() -> MessageBroker:
    return BrokerFactory.make()
''')


# --- app/main.py ---
write("main.py", '''"""Точка входа FastAPI-приложения."""

from __future__ import annotations

import logging
import sys

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import ORJSONResponse

from app.api.v1 import notifications as notifications_v1
from app.api.v1 import recipients as recipients_v1
from app.api import health
from app.core.config import settings


def _configure_logging() -> None:
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level)
    if settings.log_format == "json":
        structlog.configure(
            processors=[
                structlog.contextvars.merge_contextvars,
                structlog.processors.add_log_level,
                structlog.processors.TimeStamper(fmt="iso"),
                structlog.processors.StackInfoRenderer(),
                structlog.processors.format_exc_info,
                structlog.processors.JSONRenderer(),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(level),
            logger_factory=structlog.PrintLoggerFactory(),
            cache_logger_on_first_use=True,
        )


_configure_logging()
log = structlog.get_logger("notification_service")

app = FastAPI(
    title="Notification Service",
    version="0.1.0",
    default_response_class=ORJSONResponse,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(notifications_v1.router, prefix="/api/v1")
app.include_router(recipients_v1.router, prefix="/api/v1")


@app.on_event("startup")
async def on_startup() -> None:
    log.info("service.startup", broker=settings.notifications_broker)


@app.on_event("shutdown")
async def on_shutdown() -> None:
    log.info("service.shutdown")
''')
