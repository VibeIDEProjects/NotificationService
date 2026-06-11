"""Настройки приложения, загружаемые из ENV / .env файла."""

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
    # IT-7: алгоритм rate limit. ``fixed_window`` (default, обратная
    # совместимость) или ``token_bucket`` (сглаженный rate, без
    # всплесков на границах окна).
    notifications_rate_limiter: Literal["fixed_window", "token_bucket"] = "fixed_window"

    notifications_metrics_enabled: bool = True
    notifications_metrics_port: int = 9090

    # --- Webhook исходящий (IT-3) ---
    # Куда отправлять callback при sent->delivered, sent->failed.
    # Пустая строка = webhook выключен (no-op, никаких HTTP-вызовов).
    # В проде задаётся NOTIFICATIONS_WEBHOOK_URL=https://client.example.com/...
    notifications_webhook_url: str = ""
    # HMAC-SHA256-подпись тела. Заголовок: X-Notification-Signature.
    # Клиент проверяет: HMAC-SHA256(secret, body) == signature.
    # Если пусто — подпись не отправляется (НЕ рекомендуется в проде).
    notifications_webhook_secret: str = ""
    # Таймаут одного HTTP-вызова (сек). По умолчанию 5.
    notifications_webhook_timeout_sec: float = 5.0
    # Сколько повторов при 5xx / network errors. По умолчанию 2
    # (то есть максимум 3 попытки: первая + 2 retry).
    notifications_webhook_max_retries: int = 2
    # Базовый delay перед retry (мс). Экспоненциальный backoff:
    # delay = min(max, base * 2^(attempt-1)).
    notifications_webhook_retry_base_delay_ms: int = 500
    notifications_webhook_retry_max_delay_ms: int = 10_000

    # --- Auth (D-3 in roadmap) ---
    # Disabled by default to keep dev / docker-compose frictionless.
    # In prod set NOTIFICATIONS_AUTH_ENABLED=true and provide
    # NOTIFICATIONS_API_KEYS (CSV).
    notifications_auth_enabled: bool = False
    notifications_api_keys: str = ""
    # Endpoints under these prefixes are excluded from auth (k8s probes).
    notifications_auth_excluded_paths: str = "/health/live,/health/ready,/metrics"

    mock_sms_latency_ms: int = 50
    mock_sms_error_rate: float = 0.0
    mock_email_latency_ms: int = 80
    mock_email_error_rate: float = 0.0
    # IT-2: push-channel mock ENV. Real FCM / SberPush / APNs providers
    # would be wired through the same get_provider() switch as sms/email.
    mock_push_latency_ms: int = 60
    mock_push_error_rate: float = 0.0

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

    @property
    def api_key_set(self) -> set[str]:
        return {k.strip() for k in self.notifications_api_keys.split(",") if k.strip()}

    @property
    def auth_excluded_paths(self) -> set[str]:
        return {
            p.strip()
            for p in self.notifications_auth_excluded_paths.split(",")
            if p.strip()
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
