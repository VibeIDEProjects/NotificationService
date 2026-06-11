"""IT-6: outbox-паблишер с двумя режимами.

Режимы (mutex-группа, нельзя оба сразу):
  --watch  (по умолчанию) — long-running loop, тикает каждые
            --interval секунд. Текущее поведение.
  --once                  — один batch, потом exit. Удобно для k8s
            CronJob, pre-migration cleanup, тестов.

CLI:
  python -m app.workers.outbox_publisher --once
  python -m app.workers.outbox_publisher --watch --interval 1.0
  python -m app.workers.outbox_publisher --once --batch-size 500

Exit codes:
  0 — успех (включая случай "нечего публиковать").
  1 — внутренняя ошибка (исключение в dispatch() не поймано).
  2 — неверный CLI-аргумент (argparse, по умолчанию exit 2).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from app.core.config import settings
from app.services.notification_service import NotificationService

log = logging.getLogger(__name__)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="outbox-publisher",
        description=(
            "Публикует pending outbox-строки в брокер. "
            "Учитывает scheduled_at (D-4): строки, у которых notification "
            "имеет будущий scheduled_at, пропускаются до наступления "
            "срока."
        ),
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--once",
        action="store_true",
        help="Один batch, потом exit. Exit 0 даже если нечего публиковать.",
    )
    mode.add_argument(
        "--watch",
        action="store_true",
        default=True,  # default mode if neither is given
        help="(по умолчанию) долгоживущий цикл, тикает каждые --interval секунд.",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.5,
        help="Интервал тика в секундах (--watch). По умолчанию: 0.5.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Максимум строк на один dispatch(). По умолчанию: 100.",
    )
    return parser.parse_args(argv)


async def _run_once(batch_size: int) -> int:
    service = NotificationService()
    try:
        n = await service.dispatch(batch_size=batch_size)
        log.info("outbox.published count=%d mode=once", n)
        return n
    except Exception:
        log.exception("outbox.publisher.error mode=once")
        return -1


async def _run_watch(interval: float, batch_size: int) -> int:
    service = NotificationService()
    while True:
        try:
            n = await service.dispatch(batch_size=batch_size)
            if n > 0:
                log.info("outbox.published count=%d mode=watch", n)
        except Exception:
            log.exception("outbox.publisher.error mode=watch")
        await asyncio.sleep(interval)


async def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    logging.basicConfig(level=settings.log_level.upper(), format="%(message)s")

    if args.once:
        n = await _run_once(args.batch_size)
        return 0 if n >= 0 else 1
    return await _run_watch(args.interval, args.batch_size)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
