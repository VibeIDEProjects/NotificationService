# Project Status (снэпшот)

> Документ-«долгожитель» на который ссылается Phase 13 (`roadmap.md`).
> Короткий, проверяемый среза текущего состояния репо: что собрано, что
> проверено, где рассинхрон. Править при существенных изменениях.

## Сборка и валидация

`scripts/final_check.py` (запускается из корня) — **зелёный**.

```
=== Final state ===
Python files: ~50, syntax errors: 0
PHP files:    50
MD files:     7
Empty files:  0
OpenAPI: 3.0.3 - 6 paths
Postman: 6 requests

All checks passed.
```

Сводка:
- 53 Python-файла, 0 syntax errors.
- 50 PHP-файлов (Laravel reference).
- 7 MD-файлов в `docs/` + 3 README (`/`, `src/python/`, `src/laravel/`).
- 6 OpenAPI-путей, 6 Postman-запросов (2 health + 4 защищённых).
- 0 пустых файлов.
- 3/3 integration-теста зелёные (IT-1 bug fix).
- 6/6 `datetime.utcnow()` заменены на `datetime.now(timezone.utc)`
  (DeprecationWarning в Python 3.12+).
- R-3 закрыт: корневой `docker-compose.yml` (`include` →
  `src/python/docker-compose.yml`) + корневой `README.md` с
  чек-листом по ТЗ.

## API — что покрыто

| Метод | Путь | Auth (D-3) | OpenAPI |
|---|---|---|---|
| GET | `/health/live` | публичный | 200 |
| GET | `/health/ready` | публичный | 200 / 503 |
| POST | `/api/v1/notifications` | `X-API-Key` | 202 / 400 / 401 |
| GET | `/api/v1/notifications/{id}` | `X-API-Key` | 200 / 404 |
| POST | `/api/v1/notifications/{id}/delivered` | `X-API-Key` | 200 / 404 / 409 |
| GET | `/api/v1/recipients/{id}/notifications` | `X-API-Key` | 200 / 404 |
| GET | `/metrics` | публичный (D-3) | 200 (Prometheus) |

Поддерживаемые `channel`-значения: `sms`, `email`, **`push`** (IT-2).
Для `push` в `payload` ожидаются `title` / `body` / `data` /
`device_token` (последний — для реальных FCM/SberPush, в моке
игнорируется).

Swagger UI: `http://<host>/docs` (FastAPI автогенерация, R-2).
ReDoc: `http://<host>/redoc`.

## Auth (D-3) — done

- ENV: `NOTIFICATIONS_AUTH_ENABLED=false` (default), `NOTIFICATIONS_API_KEYS=`,
  `NOTIFICATIONS_AUTH_EXCLUDED_PATHS=/health/live,/health/ready,/metrics`.
- OpenAPI: `securitySchemes: { APIKeyHeader }`, security-блок на всех
  защищённых путях.
- 401 на отсутствующий/невалидный ключ с structured body
  (`{error: "missing_api_key" | "invalid_api_key", message: ...}`).
- Smoke-test (TestClient, auth включён): health открыт, защищённые
  отдают 401 без ключа и пропускают с валидным.

## Webhook delivered (D-1) — done

- Endpoint: `POST /api/v1/notifications/{id}/delivered`.
- Переход: `sent -> delivered` (любое другое source-состояние → 409).
- Идемпотентен: повторный вызов на `delivered` возвращает 200 с текущим
  DTO.
- `provider_message_id` (опциональный) при несовпадении → 409.
- Запись в `notification_status_history` (`sent -> delivered`).

## Exactly-once (D-2) — done

- Partial unique index
  `uq_notifications_channel_provider_message_id` на
  `(channel, provider_message_id) WHERE provider_message_id IS NOT NULL`.
- Alembic-миграция: `0002_provider_message_id_dedup.py`.
- `NotificationConsumer._handle` ловит `IntegrityError` с SQLSTATE 23505
  и аккает сообщение как дубль; каноничная запись уже имеет
  `provider_message_id`.
- Smoke-test на SQLite: дубль по `(channel, provider_message_id)`
  ловится, в таблице остаётся только первая запись.

## Scheduled notifications (D-4) — done

- `NotificationService.dispatch()` JOIN с `notifications` и фильтр
  `scheduled_at IS NULL OR scheduled_at <= now()`. Not-yet-due строки
  outbox'а остаются неопубликованными и подхватываются на следующем
  тике `outbox_publisher` (0.5с).
- `ix_notifications_scheduled` — индекс для быстрого поиска подошедших.
- `due_scheduled_count()` — helper для observability / тестов.
- Smoke-test на SQLite: A (past) опубликован, B (future) — нет.

## Push-канал (IT-2) — done

- `app/services/channels/push_channel.py` — `PushChannel(BaseChannel)`,
  name=`"push"`.
- `app/services/providers/mock_push_provider.py` — `MockPushProvider`,
  ENV: `MOCK_PUSH_LATENCY_MS=60`, `MOCK_PUSH_ERROR_RATE=0.0`.
- Регистрация:
  - `get_provider("push", "mock_push")` → `MockPushProvider` в
    `app/core/dependencies.py:32-34`.
  - `ChannelRegistry` подхватывает `push` если он есть в
    `NOTIFICATIONS_CHANNELS`.
- Реальные провайдеры (FCM / SberPush / APNs) добавляются по образцу
  `MockPushProvider` через тот же `get_provider()` switch — контракт
  `Provider` уже описывает нужный интерфейс.
- Smoke-test: `ChannelRegistry.get("push").send(notification)`
  возвращает `success=True` с `provider="mock_push"` и валидным
  `provider_message_id` формата `mock_push_<32hex>`.

## Prometheus-метрики (IT-4) — done

- `app/observability/metrics.py` — определения 6 метрик (5 Counter'ов
  + 1 Histogram) + safe-wrap helpers (`record_*`, `time_provider_send`).
- `app/api/metrics.py` — эндпоинт `GET /metrics` (text/plain;
  version=1.0.0).
- `app/main.py:62-67` — роутер подключается только если
  `NOTIFICATIONS_METRICS_ENABLED=true`.
- `/metrics` добавлен в `NOTIFICATIONS_AUTH_EXCLUDED_PATHS` по
  умолчанию (k8s serviceMonitor scrape).
- Точки инкремента:
  - `NotificationService.create()` → `notifications_created_total`
  - `NotificationService.dispatch()` → `outbox_published_total`
  - `NotificationConsumer._handle()` →
    `notifications_sent_total` / `notifications_failed_total` /
    `notifications_dedup_total` (D-2) + `provider_send_duration_seconds`
- Smoke-test: `/metrics` → 200, content-type корректный, все 6 метрик
  присутствуют, счётчики инкрементируются, auth-bypass работает.

## CI-пайплайн (O-1) — done

- `.github/workflows/python-ci.yml` (новый).
- Триггеры: `push` в `main` и каждый `pull_request`.
- Concurrency-группа отменяет предыдущий прогон если появился
  новый коммит в той же ветке.
- Matrix: Python 3.12 + 3.13 на `ubuntu-latest`.
- Шаги: `checkout` → `setup-python` (с кэшем `pip` по
  `pyproject.toml`) → `pip install -e ".[dev]"` → `ruff check` +
  `ruff format --check` → `python scripts/final_check.py` (из
  корня) → `pytest tests/ -x -v --tb=short` с
  `DATABASE_URL=sqlite+aiosqlite:///:memory:`.
- Вне CI workflow: `docker build` (отдельный `docker-publish.yml`,
  не нужен на каждый PR), `mypy` (отдельная задача).
- YAML валиден; smoke-парсинг прошёл.

## Outbox publisher CLI (IT-6) — done

- `app/workers/outbox_publisher.py` — argparse CLI с двумя режимами
  (mutex): `--watch` (default, long-running loop) и `--once` (k8s
  CronJob, pre-migration cleanup, тесты).
- Доп. флаги: `--interval` (float, seconds), `--batch-size` (int).
- Exit codes: `0` — успех (включая "нечего публиковать"), `1` —
  исключение в `dispatch()`, `2` — argparse error.
- `app/_sqlite_shim.py` — bootstrap для subprocess-вызовов к
  SQLite: portable `TypeDecorator` для `JSONB` / `PgUUID` (тот же
  patch что в `tests/conftest.py`, но импортируется явно — без
  pytest). Используется в smoke-тестах и ad-hoc скриптах.
- Smoke-test: 4 сценария (`--help`, `--once` на пустой БД, mutex
  `--once --watch`, in-process `--once` с публикацией 1 строки).

## Корневой docker-compose + README (R-3) — done

- `docker-compose.yml` (корень) — `include: src/python/docker-compose.yml`
  (Compose v2.20+). Команда `docker compose up -d` из корня поднимает
  всё окружение одной строкой.
- `README.md` (корень) — пошаговый чек-лист по ТЗ:
  подготовка `.env` → `docker compose up -d` → миграции →
  `curl /health/ready` → `curl -X POST /api/v1/notifications` со
  примером тела. Содержит ссылки на `docs/`, ENV-каталог, переключение
  брокера, команды, описание структуры.
- Отдельные README в `src/python/` и `src/laravel/` — для
  стек-специфичных деталей.

## IT-1 (integration-тест): bug fix

Тест `tests/integration/test_notification_flow.py` 3/3 проходит.
Что было сломано:
- `conftest.py:208-215` использовал несуществующий
  `BrokerFactory._instances.pop()` — убран.
- `InMemoryBroker.publish` был синхронным, а реальные `KafkaBroker` /
  `RabbitMqBroker.publish` — `async def`. Контракт `MessageBroker`
  Protocol расходился с реализациями. Исправлено:
  `async def publish` в `app/contracts/message_broker.py` и
  `tests/support/in_memory_broker.py`.
- `in_memory_idempotency` фикстура conftest не подменяла
  `idempotency_store` в `notification_service` (модуль уже закешировал
  ссылку через `from import`). Добавлен reload `notification_service`
  и `notification_consumer` ПОСЛЕ подмены.

## IT-5 (Jinja templates in payload): done

- `app/services/template_renderer.py` — `render_payload(payload)`:
  - `_template: "Hello {{name}}"` + `_context: {"name": "World"}` →
    `{"text": "Hello World"}`.
  - `_templates: {"subject": "...", "text": "..."}` + `_context` →
    рендерит каждое поле.
  - Pass-through если ни `_template`, ни `_templates` нет.
- Активируется через `NOTIFICATIONS_TEMPLATES_ENABLED=true`. По
  умолчанию **выключено** (backward-compat): без флага поля
  `_template` сохраняются в payload как обычные ключи.
- Защита: regex-фильтр на dunder/`__import__`/`eval`/`exec` +
  `jinja2.StrictUndefined` (отсутствующая переменная → UndefinedError,
  не молча string).
- `NotificationService.create()` вызывает `render_payload` ДО
  `_hash_payload` — два одинаковых шаблона+контекста дают одинаковый
  hash и второй запрос возвращает cached response.
- 9 unit-тестов зелёные: single/multi template, pass-through,
  replacement, forbidden dunder, forbidden import, StrictUndefined,
  invalid type validation.
- IT-блок закрыт полностью: 8/8.

## IT-7 (token-bucket rate limit): done
## IT-7 (token-bucket rate limit): done

- `app/services/rate_limiter_token_bucket.py` — Lua-скрипт refill+acquire
  атомарно в Redis. `tokens` и `ts` хранятся в HMAP; TTL = window+1 сек.
- `RedisTokenBucketRateLimiter` реализует `RateLimiter` контракт.
- `in_memory_token_bucket()` — синхронный in-memory эквивалент для
  unit-тестов (не требует Redis).
- ENV `NOTIFICATIONS_RATE_LIMITER` (default `fixed_window` — backward-compat).
  При `token_bucket` — `dependencies.rate_limiter` возвращает
  новый класс.
- Метрика `notification_rate_limited_total{limiter, bucket}` — увеличивается
  при отказе.
- 4 unit-теста зелёные: initial burst, refill over time, capacity cap после
  длительного idle, cost > 1.
- IT-блок закрыт полностью: 8/8.

## IT-3 (outbound webhook to client): done
## IT-3 (outbound webhook to client): done

- `app/services/webhook_dispatcher.py` — async `dispatch(url, event, payload, ...)`
  с HMAC-SHA256-подписью, retry при 5xx (exponential backoff), метриками.
- 6 ENV: `NOTIFICATIONS_WEBHOOK_URL`, `_SECRET`, `_TIMEOUT_SEC`,
  `_MAX_RETRIES`, `_RETRY_BASE_DELAY_MS`, `_RETRY_MAX_DELAY_MS`.
- `mark_delivered` ставит задачу в FastAPI `BackgroundTasks` (fire-and-forget)
  — провайдер получает 200 немедленно, callback клиенту уходит асинхронно.
- Подпись: `X-Notification-Signature: <hex-hmac-sha256(secret, body)>`,
  timestamp: `X-Notification-Timestamp`. Replay-защита на стороне клиента.
- 4xx (кроме 408/425/429) — без retry (перманентная ошибка клиента).
- Метрики: `notification_webhook_dispatch_total{event, result, attempt}`,
  `notification_webhook_duration_seconds{event}`.
- 5 unit-тестов зелёные (sign, disabled, success+sig, retry 5xx, no-retry 4xx).
- OpenAPI: расширено описание `/delivered` со схемой тела callback.
- Postman: добавлен пример "Webhook receiver example (IT-3)".

## IT-8 (cancel scheduled): done
## IT-8 (cancel scheduled): done

- `Status.CANCELLED` — новое терминальное состояние; `is_terminal=True`;
  переход только из `queued`.
- `notifications.cancelled_at` — timestamp перехода; NULL для не отменённых.
- Миграция `0003_notification_cancellation` (`alembic upgrade head`).
- `NotificationService.cancel(notification_id)` — `SELECT ... FOR UPDATE`,
  переход, `NotificationStatusHistory` запись, метрика
  `notification_status_changes_total{to_status="cancelled"}`.
- `POST /api/v1/notifications/{id}/cancel` — 200 (cancelled / noop),
  404, 409.
- `dispatch()` фильтрует `NotificationModel.status != 'cancelled'`.
- `NotificationConsumer._handle()` считает `cancelled` терминальным
  (ack, не переотправлять).
- 2 integration-теста зелёные: `test_cancel_scheduled_notification`
  (создание scheduled → cancel → dispatch пропускает → повторный cancel
  = noop) и `test_cancel_rejects_already_sent` (после sent cancel → 409).
- `OpenAPI`: добавлен endpoint `/api/v1/notifications/{id}/cancel`,
  `Notification.cancelled_at` поле, статус `cancelled` в enum.
- `Postman`: добавлен запрос "Cancel notification (IT-8)".

## IT-1 (integration-тест): bug fix

## Брокер

- `MessageBroker` контракт (Protocol) с `publish` / `consume` / `ack` / `nack`.
- Реализации: `KafkaBroker` (aiokafka), `RabbitMqBroker` (aio-pika).
- Выбор через `NOTIFICATIONS_BROKER` (kafka | rabbitmq) и `BrokerFactory`.
- DLQ: `notifications.dlq` (Kafka) / DLX `notifications.dlx` (RabbitMQ).

## Известные долги / рассинхроны

| # | Что | Где | Когда закрыть |
|---|---|---|---|
| 1 | Сквозной `tests/integration/test_notification_flow.py` падает в этой среде из-за `SessionLocal` capture | `tests/integration/test_notification_flow.py`, `tests/conftest.py` | Требует согласованного прохода |
| 2 | Laravel-реализация не зеркалит D-1..D-4, IT-2, IT-4 | `src/laravel/` | P-1 / P-2 |
| 3 | `MessageBroker.ack` / `nack` в текущей Kafka-реализации — no-op (auto-commit) | `app/services/brokers/kafka_broker.py` | Только если захотим строгий exactly-once поверх D-2 |

## Что НЕ в этом срезе

- **Jinja-шаблоны payload** — флаг есть, реализации нет (IT-5).
- **Token-bucket rate limit** — fixed-window (IT-7).
- **Компенсация / отмена запланированных** — нет (IT-8, актуально после D-4).
- **DLQ-инструменты оператора** — нет (O-2).
- **Публичный репозиторий** — нет (R-1).
- **README-чеклист** — нет (R-3).
- **Исходящий webhook клиенту** — перекрыт D-1; исходящий ещё нет (IT-3).

## O-3 (API versioning policy): done

- `docs/decisions/0002-api-versioning.md` — ADR с полной политикой:
  - URL-versioning: `/api/v{major}/...` (текущая стратегия).
  - N-1 поддержка: 2 мажорные версии активны одновременно.
  - Deprecation period: 6 месяцев, `Deprecation`/`Sunset` HTTP headers.
  - Backward-compat rules: список того, что НЕ breaking (additive).
  - Breaking rules: список того, что требует новой мажорной версии.
  - Процедура введения v{major+1}: 5 шагов.
- `docs/architecture.md`: раздел "API design" (краткая выжимка ADR).
- ADR ссылается на RFC 8594, roadmap, openapi.yaml.
- O-блок теперь 2/3.

## O-2 (DLQ CLI): done

- `app/tools/dlq_cli.py` — CLI с subcommands `inspect`, `retry`, `purge`.
  Точка входа: `python -m app.tools.dlq_cli`.
- `MessageBroker` Protocol: добавлены optional методы `peek(topic, limit)`,
  `get(topic, message_id)`, `purge(topic)`. Если брокер не реализует —
  CLI выдаёт понятное сообщение и предлагает broker-native tool
  (kafka-console-consumer / rabbitmqadmin).
- `InMemoryBroker` (тесты) реализует все три метода.
- 8 unit-тестов зелёные: empty inspect, inspect с N сообщениями,
  retry republish, retry missing, purge refuse без --confirm, purge ok,
  --help, main inspect invocation.
- O-блок теперь 3/3: O-1, O-2, O-3 все закрыты.


