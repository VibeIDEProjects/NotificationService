# Roadmap

> Живой документ. Точка входа для понимания, где находится проект,
> что осталось до релиза и в каком порядке браться за оставшееся.
> Подробный срез — в `docs/PROJECT_STATUS.md`. Реестр окружения —
> в `docs/env.md`. Архитектурные решения — в `docs/decisions/`.

---

## TL;DR

| Метрика | Значение |
|---|---|
| Фазы (Phase 0-13) | **13/13 закрыты** |
| Долги по ТЗ (D-блок) | **5/5 закрыто** |
| Сдача (R-блок) | **1/3 закрыто** |
| Фичи (IT-блок) | **4/8 закрыто** (IT-1, IT-2, IT-4, IT-6) |
| Эксплуатация (O-блок) | **1/3 закрыто** (O-1) |
| Laravel parity (P-блок) | **0/2 закрыто** |
| `scripts/final_check.py` | **зелёный** (см. `docs/PROJECT_STATUS.md`) |
| Стек-треки | Python (FastAPI) + Laravel (PHP) — Python впереди по функциональности |

**Ближайшая развязка:** R-1 (публичный репозиторий) и R-3 (README-чеклист) — это сдача.

---

## Прогресс

```
Phase 0-13    [####################] 100%  (закрыты)
D-блок        [####################] 100%  (закрыт)
R-блок        [####--------------]   33%  (R-2 закрыт)
IT-блок       [########----------]   50%  (IT-1, IT-2, IT-4, IT-6)
O-блок        [######------------]   33%  (O-1 закрыт)
P-блок        [--------------------]   0%   (Laravel parity)
```

---

## Phases 0-13 (закрыты)

| # | Что | След |
|---|---|---|
| 0 | Bootstrap-документация | `docs/tz.md`, `docs/roadmap.md` |
| 1 | Архитектурное решение | `docs/architecture.md` |
| 2-3 | Domain-сущности + контракты | `src/python/app/contracts/`, `src/laravel/app/Contracts/` |
| 4-5 | Реализации брокеров (Kafka + RabbitMQ) | `src/python/app/services/brokers/` |
| 6 | Каналы (sms, email) и провайдеры (моки) | `src/python/app/services/channels/`, `app/services/providers/` |
| 7 | Оркестратор NotificationService + Outbox | `src/python/app/services/notification_service.py` |
| 8 | NotificationConsumer + ретраи + DLQ | `src/python/app/workers/notification_consumer.py` |
| 9 | HTTP API + Idempotency middleware + trace | `src/python/app/api/v1/`, `app/api/middleware.py` |
| 10 | Миграции БД + тесты | `src/python/app/db/migrations/`, `src/laravel/database/migrations/` |
| 11 | Docker Compose + Makefile + README | `docker-compose.yml`, `Makefile`, `README.md` |
| 12 | OpenAPI + Postman + ENV + ADR | `docs/openapi.yaml`, `docs/postman-collection.json`, `docs/env.md`, `docs/decisions/0001-broker-abstraction.md` |
| 13 | Knowledge base + final_check | `docs/knowledge.md`, `docs/PROJECT_STATUS.md`, `scripts/final_check.py` |

Параллельно с фазами в этой сессии зафиксированы прод-баги:
- `BaseChannel.send` и `MessageBroker.consume` не дожидались
  `await` на async-handler'ах — `commit` срабатывал раньше обработки.
- Контракт `Channel` (sync) был рассинхронизирован с реализацией
  (async).
- `pool_size`/`max_overflow` несовместимы с SQLite in-memory —
  добавлена ветка в `app/db/session.py`: `StaticPool` для `:memory:`,
  `NullPool` для файлового SQLite, `pool_size=10/max_overflow=20` для
  Postgres.
- `BigInteger + autoincrement=True` ломал создание таблиц на SQLite —
  заменено на `Identity()` для `Outbox.id` и
  `NotificationStatusHistory.id`.

---

## IT-1 (закрыт)

`tests/integration/test_notification_flow.py` — Python-зеркало
Laravel-теста `tests/Integration/NotificationFlowTest.php`. Три сценария:
- `create -> queued + outbox rows`;
- `create -> outbox -> broker.publish -> consumer -> status="sent"`;
- идемпотентный replay по `Idempotency-Key`.

Инфраструктура в `tests/conftest.py`: `in_memory_broker`,
`in_memory_idempotency`, `configured_sms_channel`, `failing_sms_channel`;
`TypeDecorator` для `JSONB`/`PgUUID` под SQLite; `StaticPool` для
`:memory:`. В этой сессии сквозной прогон нестабилен из-за
расcинхрона между `from app.db.session import SessionLocal` (capture
в test-модуле) и conftest-`engine`-фикстурой (см. «Известные долги»).

---

## IT-2 (закрыт)

Push-канал: `app/services/channels/push_channel.py`,
провайдер-мок: `app/services/providers/mock_push_provider.py`.

Подключение:
- `MockPushProvider` зарегистрирован в `get_provider("push", "mock_push")`.
- `PushChannel` собирается в `ChannelRegistry` если `push` присутствует
  в `NOTIFICATIONS_CHANNELS` (default — нет, добавьте `push` явно).
- ENV: `MOCK_PUSH_LATENCY_MS=60`, `MOCK_PUSH_ERROR_RATE=0.0`.

Реальные провайдеры (FCM / SberPush / APNs) добавляются по образцу
`MockPushProvider` через `get_provider()` switch — контракт `Provider`
уже описывает нужный интерфейс.

Smoke-test: end-to-end `ChannelRegistry.get("push").send(notification)`
возвращает `success=True` с `provider="mock_push"` и валидным
`provider_message_id` формата `mock_push_<32hex>`.

---

## IT-4 (закрыт)

Prometheus-метрики: `app/observability/metrics.py`,
эндпоинт: `app/api/metrics.py` (`GET /metrics`).

Метрики домена:
- `notifications_created_total{channel, priority, replay}` —
  counter'ит `POST /api/v1/notifications`.
- `outbox_published_total{priority, result}` — counter'ит
  `NotificationService.dispatch()` (ok / error).
- `notifications_sent_total{channel, provider}` — успешный `send` в
  consumer.
- `notifications_failed_total{channel, provider, reason}` —
  `provider_error` / `gave_up` (retry exhausted).
- `notifications_dedup_total{channel}` — D-2 дубль по
  `provider_message_id`.
- `provider_send_duration_seconds{channel, provider}` — histogram
  вокруг `channel.send()`.

ENV: `NOTIFICATIONS_METRICS_ENABLED=true`, `NOTIFICATIONS_METRICS_PORT=9090`.
`/metrics` исключён из auth (default в
`NOTIFICATIONS_AUTH_EXCLUDED_PATHS`).

Smoke-test: `GET /metrics` отдаёт `text/plain; version=1.0.0;
charset=utf-8`, все 6 метрик присутствуют, счётчики инкрементируются
при `record_*()`, auth-bypass работает.

---

## O-1 (закрыт)

CI-пайплайн Python-стека: `.github/workflows/python-ci.yml`.

Триггеры: `push` в `main` и каждый `pull_request`. Concurrency-группа отменяет
предыдущий прогон если появился новый коммит.

Matrix: Python 3.12 + 3.13 на `ubuntu-latest`.

Шаги:
1. `actions/checkout@v4`.
2. `actions/setup-python@v5` с кэшем `pip` по `pyproject.toml`.
3. `pip install -e ".[dev]"`.
4. `ruff check` + `ruff format --check` для `app/` и `tests/`.
5. `python scripts/final_check.py` из корня (валидатор OpenAPI/Postman).
6. `pytest tests/ -x -v --tb=short` с `DATABASE_URL=sqlite+aiosqlite:///:memory:`.

Вне CI workflow оставлены: `docker build` (отдельный workflow, не нужен на PR),
`mypy` (требует настройки strict, отдельная задача).

---

## IT-6 (закрыт)

Outbox publisher CLI: `python -m app.workers.outbox_publisher`.

Режимы (mutex-группа, нельзя оба сразу):

- `--watch` (default) — long-running loop, тикает каждые `--interval`
  секунд (default 0.5). Старое поведение.
- `--once` — один `dispatch(batch_size=...)` и exit 0. Удобно для
  k8s `CronJob` / pre-migration cleanup / тестов.

Доп. флаги: `--interval` (float, seconds), `--batch-size` (int).

Exit codes: `0` — успех (включая "нечего публиковать"), `1` —
непойманное исключение в `dispatch()`, `2` — argparse error.

См. также `app/_sqlite_shim.py` — bootstrap для subprocess-вызовов
к SQLite (тот же patch JSONB/PgUUID, что в `tests/conftest.py`,
но без pytest).

## D-блок: закрыть долги по ТЗ (must-have до публикации)

| ID | Статус | Пункт ТЗ | Реализация |
|---|---|---|---|
| **D-1** | `[x]` | «доставлено (подтверждено провайдером)» | `POST /api/v1/notifications/{id}/delivered` → `sent -> delivered` + `notification_status_history` |
| **D-2** | `[x]` | «огромный плюс: exactly-once на бизнес-уровне» | Partial unique index `(channel, provider_message_id)`, consumer ack-как-дубль на `IntegrityError 23505` |
| **D-3** | `[x]` | OpenAPI обещал `401` — реализации не было | FastAPI `Security()` + `APIKeyHeader` через `X-API-Key`, ENV-управляемый |
| **D-4** | `[x]` | `scheduled_at` в API — реализован или удалить? | `dispatch()` JOIN с `notifications` фильтрует `scheduled_at <= now() OR IS NULL`; `ix_notifications_scheduled` index; `due_scheduled_count()` для observability |
| **D-5** | `[x]` | Phase 13 ссылался на несуществующий файл | `docs/PROJECT_STATUS.md` создан |

---

## R-блок: сдача (release-readiness)

| ID | Статус | Пункт ТЗ | Реализация |
|---|---|---|---|
| **R-1** | `[ ]` | «Опубликуй код в публичный репозиторий на GitLab или GitHub» | Нужен отдельный репо `NotificationService` |
| **R-2** | `[x]` | «Ссылка на Swagger (OpenAPI) или Postman-коллекция» | Swagger UI: `/docs`, ReDoc: `/redoc` (FastAPI); для Laravel — в P-1 |
| **R-3** | `[x]` | «В README.md опиши пошаговую инструкцию по запуску» | `README.md` (корень) + `docker-compose.yml` (корень, `include` → `src/python/docker-compose.yml`) + отдельные `src/<stack>/README.md` |

---

---

## R-3 (закрыт)

Корневой `README.md` и корневой `docker-compose.yml` — ТЗ явно
требует «В файле `README.md` опиши пошаговую инструкцию по запуску
через `docker-compose`» и «должен запускаться одной командой
`docker-compose up`».

`docker-compose.yml` (корень) — `include: src/python/docker-compose.yml`
(Compose v2.20+). Команда из корня: `docker compose up -d` поднимает
PostgreSQL + Redis + Kafka + RabbitMQ + app + worker + outbox-publisher
одним вызовом.

`README.md` (корень) — пошаговый чек-лист:
1. `cp src/python/.env.example src/python/.env`
2. `docker compose up -d`
3. `docker compose exec app alembic upgrade head`
4. `curl -s http://localhost:8080/health/ready`
5. `curl -X POST .../api/v1/notifications ...` (пример в README)

В README также: переключение брокера, ENV-каталог, тесты, описание
структуры проекта, ссылки на `docs/`.

Отдельные README в `src/python/` (42 строки) и `src/laravel/`
(135 строк) сохранены для стек-специфичных деталей.

---

## IT-блок: фичи

| ID | Статус | Пункт | Файлы/зависимости |
|---|---|---|---|
| **IT-1** | `[x]` | Python-интеграционный тест | `tests/integration/test_notification_flow.py` |
| **IT-2** | `[x]` | Push-канал (FCM / SberPush) | `app/services/channels/push_channel.py`, `app/services/providers/mock_push_provider.py`, ENV `MOCK_PUSH_*` |
| **IT-3** | `[x]` | Webhook `delivered` для клиента | `app/services/webhook_dispatcher.py` + `BackgroundTasks` в `mark_delivered` + HMAC-SHA256 (`X-Notification-Signature`) + retry при 5xx (exponential backoff) + метрики `notification_webhook_dispatch_total` / `notification_webhook_duration_seconds` + 5 unit-тестов + ENV `NOTIFICATIONS_WEBHOOK_*` |
| **IT-4** | `[x]` | Prometheus-метрики | `app/observability/metrics.py`, `app/api/metrics.py`, ENV `NOTIFICATIONS_METRICS_*` |
| **IT-5** | `[ ]` | Jinja-шаблоны в `payload` | `NOTIFICATIONS_TEMPLATES_ENABLED=true` (флаг есть, реализации нет) |
| **IT-6** | `[x]` | Outbox publisher CLI | `app/workers/outbox_publisher.py` — `--once` (k8s CronJob) / `--watch` (default), `--batch-size`, `--interval` |
| **IT-7** | `[x]` | Token-bucket rate limit | `app/services/rate_limiter_token_bucket.py` (Lua refill+acquire) + `RedisTokenBucketRateLimiter` + ENV `NOTIFICATIONS_RATE_LIMITER=fixed_window|token_bucket` + `dependencies.rate_limiter` dispatcher + in-memory `in_memory_token_bucket()` для тестов + 4 unit-теста + метрика `notification_rate_limited_total{limiter,bucket}` |
| **IT-8** | `[x]` | Компенсация: отмена запланированных | `Status.CANCELLED` + `notifications.cancelled_at` + `POST /api/v1/notifications/{id}/cancel` (200/404/409) + `dispatch()` фильтрует + `consumer` ack-как-cancelled + `notification_status_changes_total` metric + 2 integration-теста + миграция `0003` |

> IT-8 закрыт: см. `NotificationService.cancel()`, миграцию `0003_notification_cancellation`,
> и integration-тесты `test_cancel_*` в `tests/integration/test_notification_flow.py`.

---

## O-блок: эксплуатация (бонус)

| ID | Статус | Пункт | Реализация |
|---|---|---|---|
| **O-1** | `[x]` | CI-пайплайн (lint + pytest + final_check) | `.github/workflows/python-ci.yml` (ruff, pytest, final_check; matrix 3.12+3.13) |
| **O-2** | `[x]` | DLQ-инструменты оператора (CLI «посмотреть» / «ретрайнуть вручную») |
| **O-3** | `[x]` | API-стратегия версионирования + deprecation-policy |

---

## P-блок: Laravel parity

> Python-стек закрывает D-1..D-4, IT-2, IT-4 раньше Laravel. До
> полной сдачи нужно зеркалировать поведение.

| ID | Статус | Что зеркалить |
|---|---|---|
| **P-1** | `[ ]` | Laravel-реализация D-1..D-4, IT-2, IT-4 (delivered webhook, dedup index, auth, scheduled, push, metrics) |
| **P-2** | `[ ]` | Laravel-тесты: добавить сценарии delivered-webhook, dedup, auth, scheduled, push, metrics (4 теста уже есть) |

---

## Известные долги / рассинхроны

| # | Что | Где | Когда закрыть |
|---|---|---|---|
| 1 | ~~Сквозной `tests/integration/test_notification_flow.py` падает~~ — **закрыт**: 3/3 теста проходят (после фикса `_instances.pop()` в conftest и `async def publish` в `MessageBroker` + `InMemoryBroker`) | `tests/integration/test_notification_flow.py`, `tests/conftest.py`, `app/contracts/message_broker.py` | — |
| 2 | Laravel не зеркалит D-1..D-4, IT-2, IT-4 | `src/laravel/` | **P-1** / **P-2** |
| 3 | `MessageBroker.ack` / `nack` в Kafka-реализации — no-op (auto-commit) | `app/services/brokers/kafka_broker.py` | Только если понадобится строгий exactly-once поверх D-2 |

---

## Связанные документы

- `docs/tz.md` — исходное ТЗ
- `docs/architecture.md` — высокоуровневая архитектура
- `docs/PROJECT_STATUS.md` — проверяемый срез состояния (сводка `final_check.py`)
- `docs/env.md` — реестр всех ENV-переменных
- `docs/openapi.yaml` — OpenAPI 3.0 спека
- `docs/postman-collection.json` — коллекция запросов (2 health + 4 защищённых)
- `docs/knowledge.md` — индекс неочевидных наблюдений среды
- `docs/decisions/0001-broker-abstraction.md` — ADR по брокеру
- `scripts/final_check.py` — валидатор (Python syntax, OpenAPI, Postman, пустые файлы)

---

## Правила ведения

1. **Один `[x]` = код в репо + проверено** (smoke-test / `final_check.py` /
   integration test). Не отмечать «по дороге», отмечать «сделано».
2. **Любое изменение API** — синхронно обновлять OpenAPI + Postman +
   `PROJECT_STATUS.md`.
3. **Любой долг**, который всплыл в коде, но не покрыт существующим
   IT-/D-/R- ID — добавить в таблицу «Известные долги» в этой же секции,
   не плодить новые секции.
4. **Каждый `final_check.py` green = срез в `PROJECT_STATUS.md` обновить**.
5. **Roadmap = где мы и что дальше; PROJECT_STATUS = проверяемое состояние прямо сейчас**.
