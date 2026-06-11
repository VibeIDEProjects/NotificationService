"""IT-3: исходящий webhook клиенту при смене статуса.

Сценарий: клиентский сервис хочет знать, когда его notification
доставлено / failed / cancelled. Вместо polling-а по
``GET /api/v1/recipients/{id}/notifications`` он регистрирует
callback URL, и мы шлём POST при каждом терминальном переходе.

Безопасность:
  - Тело подписывается HMAC-SHA256 (header ``X-Notification-Signature``).
  - Клиент проверяет: ``HMAC-SHA256(secret, raw_body) == signature``.
  - ``timestamp`` (header ``X-Notification-Timestamp``) защищает от
    replay-атак; клиент отбрасывает события старше N минут.

Retry:
  - При 5xx или network error: ``max_retries`` повторов с
    exponential backoff (``base * 2^(n-1)``, capped at max_delay).
  - При 4xx (кроме 408/429): повтора нет, считаем перманентной ошибкой.
  - 2xx: success.

Метрики:
  - ``notification_webhook_dispatch_total{result}`` (ok | retry | error).
  - ``notification_webhook_duration_seconds`` (histogram).

Fire-and-forget из API-обработчика: ``mark_delivered`` ставит задачу
в ``BackgroundTasks`` и сразу возвращает 200 провайдеру. Клиент
получает callback через миллисекунды-секунды.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import settings
from app.observability import metrics as obs

log = logging.getLogger(__name__)


def _sign(secret: str, body: bytes) -> str:
    """HMAC-SHA256, hex-encoded. Клиент делает то же самое."""
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


async def dispatch(
    url: str,
    event: str,
    payload: dict[str, Any],
    *,
    secret: str | None = None,
    timeout_sec: float | None = None,
    max_retries: int | None = None,
) -> bool:
    """Отправить POST на ``url``. Возвращает True при 2xx-ответе.

    No-op если ``url`` пустой (webhook выключен в ENV).
    Никогда не поднимает исключений наружу — все ошибки логируются
    как warning и инкрементируют метрику ``result=error``.
    """
    if not url:
        return True  # webhook отключён, нечего слать

    secret = secret if secret is not None else settings.notifications_webhook_secret
    timeout = timeout_sec or settings.notifications_webhook_timeout_sec
    max_attempts = (max_retries + 1) if max_retries is not None else (settings.notifications_webhook_max_retries + 1)

    body_dict = {
        "event": event,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": payload,
    }
    body_bytes = json.dumps(body_dict, separators=(",", ":"), sort_keys=True).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "notification-service-webhook/1.0",
    }
    if secret:
        headers["X-Notification-Signature"] = _sign(secret, body_bytes)
        headers["X-Notification-Timestamp"] = body_dict["timestamp"]

    base_delay = settings.notifications_webhook_retry_base_delay_ms / 1000.0
    max_delay = settings.notifications_webhook_retry_max_delay_ms / 1000.0

    last_err: str = ""
    for attempt in range(1, max_attempts + 1):
        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(url, content=body_bytes, headers=headers)
            elapsed = time.perf_counter() - start
            obs.observe_webhook_duration(event=event, seconds=elapsed)

            if 200 <= resp.status_code < 300:
                obs.record_webhook_dispatch(event=event, result="ok", attempt=str(attempt))
                log.info(
                    "webhook.dispatch.ok event=%s url=%s status=%d attempt=%d",
                    event, url, resp.status_code, attempt,
                )
                return True

            # 4xx (кроме 408 Request Timeout, 425 Too Early, 429 Too Many Requests) — нет retry
            if 400 <= resp.status_code < 500 and resp.status_code not in (408, 425, 429):
                obs.record_webhook_dispatch(event=event, result="error", attempt=str(attempt))
                log.warning(
                    "webhook.dispatch.client_error event=%s url=%s status=%d body=%s",
                    event, url, resp.status_code, resp.text[:200],
                )
                return False

            last_err = f"HTTP {resp.status_code}"
        except (httpx.RequestError, asyncio.TimeoutError) as exc:
            elapsed = time.perf_counter() - start
            obs.observe_webhook_duration(event=event, seconds=elapsed)
            last_err = f"{type(exc).__name__}: {exc}"

        # Повтор (если ещё есть попытки)
        if attempt < max_attempts:
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
            obs.record_webhook_dispatch(event=event, result="retry", attempt=str(attempt))
            log.warning(
                "webhook.dispatch.retry event=%s url=%s attempt=%d err=%s delay=%.2fs",
                event, url, attempt, last_err, delay,
            )
            await asyncio.sleep(delay)

    obs.record_webhook_dispatch(event=event, result="error", attempt=str(max_attempts))
    log.error(
        "webhook.dispatch.failed event=%s url=%s attempts=%d last_err=%s",
        event, url, max_attempts, last_err,
    )
    return False
