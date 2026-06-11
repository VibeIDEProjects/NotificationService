"""IT-4: Prometheus-метрики домена.

Все метрики — singleton'ы на уровне модуля. Подключение в бизнес-код —
через прямой вызов (никакой DI-обвязки): метрики — это глобальный
side-effect, который не нужно мокать в каждом тесте.

Метрики:

| Имя | Тип | Метки | Где инкрементируется |
|---|---|---|---|
| ``notifications_created_total`` | Counter | channel, priority, replay | `NotificationService.create()` |
| ``outbox_published_total`` | Counter | priority, result | `NotificationService.dispatch()` |
| ``notifications_sent_total`` | Counter | channel, provider | `NotificationConsumer._handle()` (success) |
| ``notifications_failed_total`` | Counter | channel, provider, reason | `_handle()` (fail / give_up) |
| ``notifications_dedup_total`` | Counter | channel | `_handle()` (D-2 dedup) |
| ``notification_status_changes_total`` | Counter | channel, to_status | `NotificationService.cancel()` (IT-8) |
| ``notification_webhook_dispatch_total`` | Counter | event, result, attempt | `webhook_dispatcher.dispatch()` (IT-3) |
| ``notification_webhook_duration_seconds`` | Histogram | event | `webhook_dispatcher.dispatch()` (IT-3) |
| ``provider_send_duration_seconds`` | Histogram | channel, provider | `_handle()` (время ``channel.send``) |

Отдача — через ``/metrics`` (см. ``app/api/metrics.py``).

Принципы:
- Никогда не выбрасываем исключение из инкрементов — счётчики не должны
  ломать бизнес-код. Любые ошибки логируются как warning, не поднимаются.
- Никаких heavy-зависимостей: только ``prometheus_client`` (уже в
  ``pyproject.toml``). ``prometheus-fastapi-instrumentator`` не нужен.
"""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from typing import Iterator

from prometheus_client import Counter, Histogram

log = logging.getLogger(__name__)

# Counter'ы
notifications_created_total = Counter(
    "notifications_created_total",
    "Number of notification creation calls accepted by the API.",
    labelnames=("channel", "priority", "replay"),
)

outbox_published_total = Counter(
    "outbox_published_total",
    "Outbox rows published to the broker.",
    labelnames=("priority", "result"),  # result: ok | error
)

notifications_sent_total = Counter(
    "notifications_sent_total",
    "Notifications that reached a provider and were acknowledged as sent.",
    labelnames=("channel", "provider"),
)

notifications_failed_total = Counter(
    "notifications_failed_total",
    "Notifications that failed at a provider and either went to DLQ or were nack'd.",
    labelnames=("channel", "provider", "reason"),  # reason: provider_error | gave_up
)

notifications_dedup_total = Counter(
    "notifications_dedup_total",
    "Notifications that hit the D-2 unique-index dedup and were acked as duplicates.",
    labelnames=("channel",),
)

notification_status_changes_total = Counter(
    "notification_status_changes_total",
    "Counter for terminal status transitions (used by cancel flow). IT-8.",
    labelnames=("channel", "to_status"),
)

notification_webhook_dispatch_total = Counter(
    "notification_webhook_dispatch_total",
    "Outbound webhook dispatches (IT-3). result: ok|retry|error.",
    labelnames=("event", "result", "attempt"),
)

notification_rate_limited_total = Counter(
    "notification_rate_limited_total",
    "Rate-limited operations (IT-7). bucket is the logical key "
    "(e.g. 'recipient:{id}' or 'provider:{name}').",
    labelnames=("limiter", "bucket"),
)

# Histogram'ы
provider_send_duration_seconds = Histogram(
    "provider_send_duration_seconds",
    "Time spent in the provider's `send` call (seconds).",
    labelnames=("channel", "provider"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

notification_webhook_duration_seconds = Histogram(
    "notification_webhook_duration_seconds",
    "Time of one outbound webhook HTTP call (seconds). IT-3.",
    labelnames=("event",),
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
)


def _safe_inc(counter: Counter, **labels: str) -> None:
    """Инкрементирует счётчик, никогда не поднимая исключений.

    Метки Prometheus client должны быть строками; приводим защитно.
    """
    try:
        clean = {k: str(v) for k, v in labels.items()}
        counter.labels(**clean).inc()
    except Exception as exc:  # noqa: BLE001 - safety net
        log.warning("metrics.inc.failed counter=%s err=%s", counter._name, exc)


def _safe_observe(hist: Histogram, value: float, **labels: str) -> None:
    try:
        clean = {k: str(v) for k, v in labels.items()}
        hist.labels(**clean).observe(value)
    except Exception as exc:  # noqa: BLE001
        log.warning("metrics.observe.failed hist=%s err=%s", hist._name, exc)


@contextmanager
def time_provider_send(channel: str, provider: str) -> Iterator[None]:
    """Context manager: засекает время работы провайдера в histogram.

    Используется в ``NotificationConsumer._handle()`` вокруг вызова
    ``channel.send(notification)``. По выходу из блока — даже при
    исключении — наблюдение уже записано.
    """
    start = time.perf_counter()
    try:
        yield
    finally:
        _safe_observe(
            provider_send_duration_seconds,
            time.perf_counter() - start,
            channel=channel,
            provider=provider,
        )


# Convenience-функции, чтобы в вызывающем коде не возиться с labels.

def record_created(channel: str, priority: str, replay: bool) -> None:
    _safe_inc(
        notifications_created_total,
        channel=channel,
        priority=priority,
        replay="true" if replay else "false",
    )


def record_outbox_published(priority: str, ok: bool) -> None:
    _safe_inc(
        outbox_published_total,
        priority=priority,
        result="ok" if ok else "error",
    )


def record_sent(channel: str, provider: str) -> None:
    _safe_inc(notifications_sent_total, channel=channel, provider=provider)


def record_failed(channel: str, provider: str | None, reason: str) -> None:
    _safe_inc(
        notifications_failed_total,
        channel=channel,
        provider=provider or "unknown",
        reason=reason,
    )


def record_dedup(channel: str) -> None:
    _safe_inc(notifications_dedup_total, channel=channel)


def record_status_change(channel: str, to_status: str) -> None:
    """IT-8: общее observability-событие смены статуса (cancel и т.п.)."""
    _safe_inc(
        notification_status_changes_total,
        channel=channel,
        to_status=to_status,
    )


def record_rate_limited(limiter: str, bucket: str) -> None:
    """IT-7: событие отказа rate limiter'а."""
    _safe_inc(
        notification_rate_limited_total,
        limiter=limiter,
        bucket=bucket,
    )


def record_webhook_dispatch(event: str, result: str, attempt: str) -> None:
    """IT-3: исходящий webhook — результат попытки."""
    _safe_inc(
        notification_webhook_dispatch_total,
        event=event,
        result=result,
        attempt=attempt,
    )


def observe_webhook_duration(event: str, seconds: float) -> None:
    """IT-3: длительность одного HTTP-вызова webhook."""
    try:
        notification_webhook_duration_seconds.labels(event=event).observe(seconds)
    except Exception as exc:  # noqa: BLE001
        log.warning("metrics.observe.failed hist=%s err=%s", "webhook_duration", exc)
