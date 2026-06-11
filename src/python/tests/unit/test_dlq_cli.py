"""Smoke-test for O-2 DLQ CLI."""

from __future__ import annotations

import asyncio
import json
import sys
from unittest.mock import patch

import pytest

from app.tools import dlq_cli
from tests.support.in_memory_broker import InMemoryBroker


@pytest.fixture
def fake_broker() -> InMemoryBroker:
    return InMemoryBroker()


@pytest.mark.asyncio
async def test_inspect_empty(fake_broker: InMemoryBroker) -> None:
    with patch("app.tools.dlq_cli.broker", return_value=fake_broker):
        rc = await dlq_cli._inspect(limit=5)
    assert rc == 0


@pytest.mark.asyncio
async def test_inspect_with_messages(fake_broker: InMemoryBroker) -> None:
    topic = "notifications.dlq"
    for i in range(3):
        await fake_broker.publish(topic, {"id": i, "text": f"msg {i}"},
                                  headers={"priority": "marketing", "message_id": f"id-{i}"})
    with patch("app.tools.dlq_cli.broker", return_value=fake_broker):
        rc = await dlq_cli._inspect(limit=10)
    assert rc == 3


@pytest.mark.asyncio
async def test_retry_republishes(fake_broker: InMemoryBroker) -> None:
    dlq = "notifications.dlq"
    target = "notifications.marketing"
    await fake_broker.publish(dlq, {"id": "abc", "text": "x"},
                              headers={"priority": "marketing", "message_id": "msg-1"})
    with patch("app.tools.dlq_cli.broker", return_value=fake_broker):
        rc = await dlq_cli._retry("msg-1")
    assert rc == 0
    # Сообщение появилось в основной очереди
    assert any(m["message_id"] == "msg-1" and m["topic"] == target
               for m in fake_broker.messages)


@pytest.mark.asyncio
async def test_retry_missing_returns_2(fake_broker: InMemoryBroker) -> None:
    with patch("app.tools.dlq_cli.broker", return_value=fake_broker):
        rc = await dlq_cli._retry("nonexistent")
    assert rc == 2


@pytest.mark.asyncio
async def test_purge_refuses_without_confirm(fake_broker: InMemoryBroker) -> None:
    with patch("app.tools.dlq_cli.broker", return_value=fake_broker):
        rc = await dlq_cli._purge(confirm=False)
    assert rc == 1


@pytest.mark.asyncio
async def test_purge_with_confirm(fake_broker: InMemoryBroker) -> None:
    dlq = "notifications.dlq"
    for i in range(2):
        await fake_broker.publish(dlq, {"id": i},
                                  headers={"priority": "marketing", "message_id": f"m{i}"})
    with patch("app.tools.dlq_cli.broker", return_value=fake_broker):
        rc = await dlq_cli._purge(confirm=True)
    assert rc == 0
    # DLQ пуста
    msgs = await fake_broker.peek(dlq, limit=10)
    assert len(msgs) == 0


def test_main_help(capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        dlq_cli.main(["--help"])
    assert exc.value.code == 0


def test_main_inspect_invokes(capsys) -> None:
    fake = InMemoryBroker()
    with patch("app.tools.dlq_cli.broker", return_value=fake):
        rc = dlq_cli.main(["inspect", "--limit", "5"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "DLQ" in out
