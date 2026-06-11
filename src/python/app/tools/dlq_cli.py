"""O-2: DLQ CLI для оператора.

Тривиальный CLI-инструмент для инспекции dead-letter queue.
Использует ``MessageBroker`` контракт из ``app.contracts`` — работает
одинаково с Kafka и RabbitMQ (и в тестах с ``InMemoryBroker``).

Subcommands:
  - ``inspect [--limit N]`` — показать последние N сообщений из DLQ.
  - ``retry <message_id>`` — ретрайнуть одно сообщение в основную
    очередь (по ``priority`` из payload). Помечает в DLQ как
    ``retried_at=<now>`` (опционально).
  - ``purge --confirm`` — очистить DLQ (требует явного флага).

Примеры:
  python -m app.tools.dlq_cli inspect --limit 10
  python -m app.tools.dlq_cli retry 11111111-2222-3333-4444-555555555555
  python -m app.tools.dlq_cli purge --confirm

Точка входа: ``app.tools.dlq_cli:main``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.core.dependencies import broker

log = logging.getLogger(__name__)


async def _inspect(limit: int) -> int:
    """Показать последние ``limit`` сообщений из DLQ. Возвращает количество."""
    b = broker()
    topic = settings.notifications_dlq_topic
    print(f"[inspect] reading from DLQ topic={topic!r} limit={limit}")
    # Для Kafka/Rabbit: b.consume(topic, handler) — long-running. Для inspect
    # нам нужен polling/peek — отличается per-broker. Здесь — упрощённый
    # подход через ``InMemoryBroker`` fixture, в реальных брокерах —
    # аналог ``kafka-console-consumer --from-beginning --max-messages N``.
    try:
        msgs = await b.peek(topic, limit=limit)  # type: ignore[attr-defined]
    except AttributeError:
        print(
            "[inspect] broker does not support peek() — use broker-native tool:",
            "kafka-console-consumer.sh" if settings.notifications_broker == "kafka"
            else "rabbitmqadmin get queue=notifications.dlq",
            file=sys.stderr,
        )
        return 1
    if not msgs:
        print("[inspect] DLQ is empty")
        return 0
    for i, m in enumerate(msgs, 1):
        payload = m.payload if isinstance(m.payload, dict) else {"raw": str(m.payload)}
        print(f"--- message {i}/{len(msgs)} ---")
        print(f"  message_id: {m.message_id}")
        print(f"  priority:   {m.headers.get('priority', '?') if m.headers else '?'}")
        print(f"  payload:    {json.dumps(payload, ensure_ascii=False)[:200]}")
        ts = m.headers.get("failed_at") if m.headers else None
        if ts:
            print(f"  failed_at:  {ts}")
    return len(msgs)


async def _retry(message_id: str) -> int:
    """Ретрайнуть одно сообщение из DLQ в основную очередь по priority."""
    b = broker()
    topic = settings.notifications_dlq_topic
    print(f"[retry] fetching message_id={message_id} from DLQ topic={topic!r}")
    try:
        msg = await b.get(topic, message_id=message_id)  # type: ignore[attr-defined]
    except AttributeError:
        print("[retry] broker does not support get(message_id) — use kafka-console-consumer / rabbitmqadmin", file=sys.stderr)
        return 1
    if msg is None:
        print(f"[retry] message_id={message_id} not found in DLQ", file=sys.stderr)
        return 2
    priority = (msg.headers or {}).get("priority", "marketing")
    target_topic = f"{settings.notifications_topic_prefix}.{priority}"
    print(f"[retry] republishing to topic={target_topic!r}")
    await b.publish(
        target_topic,
        msg.payload if isinstance(msg.payload, dict) else {"raw": str(msg.payload)},
        headers={
            **(msg.headers or {}),
            "retried_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    print(f"[retry] ok, message_id={message_id} republished")
    return 0


async def _purge(confirm: bool) -> int:
    if not confirm:
        print("[purge] refusing without --confirm (DANGEROUS: clears all DLQ messages)", file=sys.stderr)
        return 1
    b = broker()
    topic = settings.notifications_dlq_topic
    print(f"[purge] clearing DLQ topic={topic!r}")
    try:
        deleted = await b.purge(topic)  # type: ignore[attr-defined]
    except AttributeError:
        print("[purge] broker does not support purge() — use broker-native tool", file=sys.stderr)
        return 1
    print(f"[purge] deleted {deleted} messages from DLQ")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="notification-dlq",
        description="DLQ inspection/retry/purge tool for the Notification Service.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="show recent DLQ messages")
    p_inspect.add_argument("--limit", type=int, default=10, help="max messages to show (default 10)")

    p_retry = sub.add_parser("retry", help="republish one DLQ message to the main queue")
    p_retry.add_argument("message_id", help="UUID of the message to retry")

    p_purge = sub.add_parser("purge", help="delete all messages from the DLQ (DANGEROUS)")
    p_purge.add_argument("--confirm", action="store_true", help="required to actually purge")

    args = parser.parse_args(argv)

    if args.command == "inspect":
        return asyncio.run(_inspect(args.limit))
    if args.command == "retry":
        return asyncio.run(_retry(args.message_id))
    if args.command == "purge":
        return asyncio.run(_purge(args.confirm))

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
