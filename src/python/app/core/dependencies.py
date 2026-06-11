"""DI / фабрики зависимостей."""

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
    if channel == "push" and name == "mock_push":
        from app.services.providers.mock_push_provider import MockPushProvider
        return MockPushProvider()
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
    # IT-7: выбираем реализацию по настройке. Backward-compat: default
    # остаётся fixed_window.
    if settings.notifications_rate_limiter == "token_bucket":
        from app.services.rate_limiter_token_bucket import RedisTokenBucketRateLimiter
        return RedisTokenBucketRateLimiter()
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
