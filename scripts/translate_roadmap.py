"""Перевод docs/roadmap.md на русский. IT-номера и имена фаз оставляем английскими."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
TARGET = ROOT / "docs" / "roadmap.md"

CONTENT = r"""# Roadmap (снэпшот статуса)

Живой документ. Обновляется по мере завершения фаз.

## Сделано (Phases 0-13)

- Phase 0: Bootstrap-документация (`tz.md`, этот `roadmap.md`).
- Phase 1: Архитектурное решение (`docs/architecture.md`).
- Phase 2-3: Domain-сущности + контракты (Laravel + Python).
- Phase 4-5: Реализации брокеров (Kafka + RabbitMQ).
- Phase 6: Каналы (sms, email) и провайдеры (моки).
- Phase 7: Оркестратор NotificationService + паттерн Outbox.
- Phase 8: NotificationConsumer + экспоненциальные ретраи + DLQ.
- Phase 9: HTTP API + middleware Idempotency-Key + проброс trace.
- Phase 10: Миграции БД + тесты (Laravel: 4 теста, Python: conftest).
- Phase 11: Docker Compose + Makefile + README для обоих стеков.
- Phase 12: OpenAPI 3.0 спека + Postman-коллекция + реестр ENV + ADR.
- Phase 13: Knowledge base (`docs/PROJECT_STATUS.md`) + `scripts/final_check.py`.

## Открытая работа (следующие итерации)

- **IT-1**: Python-интеграционный тест (`tests/integration/test_notification_flow.py`)
  по образцу Laravel-теста. `InMemoryBroker`-стаб и SQLAlchemy-фикстура
  уже подключены в `conftest.py`.
- **IT-2**: Push-канал (FCM / SberPush) — добавить `PushChannel`,
  `MockPushProvider`, зарегистрировать в `ChannelRegistry`.
- **IT-3**: Webhook для статуса `delivered` — `POST /api/v1/notifications/{id}/delivered`,
  выставить `delivered_at`, вставить в `notification_status_history`.
- **IT-4**: Endpoint метрик Prometheus — `prometheus-fastapi-instrumentator`
  (Python) / `spatie/laravel-prometheus` (Laravel).
- **IT-5**: Jinja-шаблоны в `payload` (`NOTIFICATIONS_TEMPLATES_ENABLED=true`).
- **IT-6**: Outbox publisher как единый бинарник с режимами `--once` / `--watch`.
- **IT-7**: Token-bucket rate limit через Redis Lua (заменяет fixed-window).
- **IT-8**: Компенсирующее действие: отмена запланированных уведомлений.

## Последняя валидация

Запустите `python scripts/final_check.py` из корня проекта.

Ожидаемый вывод:
```
Python files: 40, syntax errors: 0
PHP files:    50
MD files:     5
Empty files:  0
OpenAPI: 3.0.3 - 5 paths
Postman: 5 requests
All checks passed.
```
"""


def main() -> None:
    TARGET.write_text(CONTENT, encoding="utf-8")
    size = TARGET.stat().st_size
    print(f"OK: {TARGET} ({size} bytes)")


if __name__ == "__main__":
    main()
