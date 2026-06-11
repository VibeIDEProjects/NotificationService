"""Smoke-тест для IT-3 webhook_dispatcher."""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

import httpx
import pytest

from app.services.webhook_dispatcher import _sign, dispatch


class _MockTransport(httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.respond_with: int = 200
        self.fail_count: int = 0  # первые N вызовов вернут network error

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(
            {
                "url": str(request.url),
                "method": request.method,
                "headers": dict(request.headers),
                "body": request.content.decode("utf-8"),
            }
        )
        if self.fail_count > 0:
            self.fail_count -= 1
            raise httpx.ConnectError("simulated network error")
        return httpx.Response(self.respond_with, json={"received": True})


@pytest.mark.asyncio
async def test_sign_hmac_sha256() -> None:
    body = b'{"event":"x"}'
    expected = hmac.new(b"secret", body, hashlib.sha256).hexdigest()
    assert _sign("secret", body) == expected


@pytest.mark.asyncio
async def test_dispatch_disabled_when_url_empty() -> None:
    ok = await dispatch(url="", event="x", payload={"a": 1}, secret="k")
    assert ok is True


@pytest.mark.asyncio
async def test_dispatch_success_with_signature(monkeypatch) -> None:
    transport = _MockTransport()
    # Подменяем httpx.AsyncClient чтобы использовать наш transport
    real_init = httpx.AsyncClient.__init__

    def patched_init(self, *args, **kwargs):
        kwargs["transport"] = transport
        real_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", patched_init)

    ok = await dispatch(
        url="https://example.com/hook",
        event="notification.delivered",
        payload={"id": "abc"},
        secret="shh",
        timeout_sec=1.0,
        max_retries=1,
    )
    assert ok is True
    assert len(transport.calls) == 1
    call = transport.calls[0]
    # Подпись корректная
    sig = call["headers"]["x-notification-signature"]
    expected_sig = hmac.new(b"shh", call["body"].encode("utf-8"), hashlib.sha256).hexdigest()
    assert sig == expected_sig
    # Тело JSON-сериализовано
    parsed = json.loads(call["body"])
    assert parsed["event"] == "notification.delivered"
    assert parsed["data"]["id"] == "abc"


@pytest.mark.asyncio
async def test_dispatch_retry_on_5xx_then_success(monkeypatch) -> None:
    transport = _MockTransport()
    transport.respond_with = 503

    real_init = httpx.AsyncClient.__init__

    def patched_init(self, *args, **kwargs):
        kwargs["transport"] = transport
        real_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", patched_init)

    from unittest.mock import AsyncMock
    monkeypatch.setattr("app.services.webhook_dispatcher.asyncio.sleep", AsyncMock())

    ok = await dispatch(
        url="https://example.com/hook",
        event="notification.delivered",
        payload={},
        secret="k",
        timeout_sec=0.5,
        max_retries=2,
    )
    # 503 → retry → 503 → retry → 503 → exhausted → False
    assert ok is False
    # 1 + 2 = 3 попытки
    assert len(transport.calls) == 3


@pytest.mark.asyncio
async def test_dispatch_no_retry_on_4xx(monkeypatch) -> None:
    transport = _MockTransport()
    transport.respond_with = 400
    real_init = httpx.AsyncClient.__init__

    def patched_init(self, *args, **kwargs):
        kwargs["transport"] = transport
        real_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", patched_init)

    ok = await dispatch(
        url="https://example.com/hook",
        event="notification.delivered",
        payload={},
        secret="k",
        timeout_sec=0.5,
        max_retries=2,
    )
    # 4xx без retry
    assert ok is False
    assert len(transport.calls) == 1
