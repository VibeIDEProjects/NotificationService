# Notification Service

[![CI](https://github.com/VibeIDEProjects/Main/actions/workflows/python-ci.yml/badge.svg)](.github/workflows/python-ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![Tests](https://img.shields.io/badge/tests-31%2F31-brightgreen)
![OpenAPI](https://img.shields.io/badge/OpenAPI-3.0.3-6BA539)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

Асинхронный микросервис массовых уведомлений (SMS / Email / Push) с
гарантиями доставки (at-least-once + идемпотентность), приоритезацией
транзакционного трафика и подключаемой архитектурой брокеров
(Kafka / RabbitMQ) и шлюзов.

**Две реализации с идентичным API-контрактом:**

| Реализация | Стек | Папка | Статус |
|---|---|---|---|
| Python | Python 3.12 / FastAPI / SQLAlchemy (async) | `src/python/` | **Production-ready** (31/31 тестов) |
| Laravel | PHP 8.3 / Laravel 11 / Eloquent / PDO | `src/laravel/` | Reference, см. P-1 |

Стек по ТЗ: PostgreSQL, Kafka или RabbitMQ, Redis (идемпотентность + rate-limit).

## 🧭 Что внутри

- **Двухуровневая идемпотентность** — заголовок `Idempotency-Key` (Redis)
  + `payload_hash` (sha256) в БД. Защита от дублей на стороне сервиса.
- **Transactional Outbox** — запись в `notifications` + `outbox` в одной
  транзакции, фоновая публикация в брокер. Никаких потерянных сообщений.
- **Приоритезация** — 3 очереди (`transactional` / `critical` / `marketing`)
  с разным параллелизмом. Транзакционный трафик обгоняет маркетинг.
- **Двухуровневая retry** — exponential backoff внутри consumer'а + DLQ
  для poison messages. Retry настраивается через ENV.
- **Плагин-архитектура брокеров** — `MessageBroker` Protocol, реализации
  Kafka и RabbitMQ. Переключение одной ENV: `NOTIFICATIONS_BROKER`.
- **Webhook клиенту при delivered** — fire-and-forget POST с HMAC-SHA256
  подписью и retry при 5xx. См. [Webhook](#-webhook-клиенту).
- **Jinja-шаблоны в payload** — `payload: {_template: "Hi {{name}}", _context: {...}}`.
  Активируется `NOTIFICATIONS_TEMPLATES_ENABLED=true`. См. [Шаблоны](#-jinja-шаблоны).
- **Token-bucket rate limit** — сглаженный rate (Redis Lua). Включается
  `NOTIFICATIONS_RATE_LIMITER=token_bucket`. См. [Rate limit](#-rate-limit).
- **Cancel scheduled** — `POST /api/v1/notifications/{id}/cancel`.
  Только для `queued`, идемпотентный 200 noop на повторе, 409 на sent/failed.
- **DLQ CLI** — `python -m app.tools.dlq_cli {inspect,retry,purge}`.
  Операционная инспекция, ретрай, очистка DLQ.
- **Prometheus метрики** — `notifications_sent_total`,
  `notification_webhook_dispatch_total`, `notification_rate_limited_total`,
  `provider_send_duration_seconds` и др. Эндпоинт `/metrics`.

## 🚀 Быстрый старт (Python, одна команда)

```bash
# 1. Подготовить .env
cp src/python/.env.example src/python/.env

# 2. Поднять всё окружение (PostgreSQL + Redis + Kafka + RabbitMQ + app + worker + outbox-publisher)
docker compose up -d

# 3. Дождаться старта (10-15 секунд), затем миграции
docker compose exec app alembic upgrade head

# 4. Проверить готовность
curl -s http://localhost:8080/health/ready | python -m json.tool
```

После этого:
- API доступен на `http://localhost:8080`
- Swagger UI: `http://localhost:8080/docs`
- ReDoc: `http://localhost:8080/redoc`
- RabbitMQ management: `http://localhost:15672` (notifications / notifications)
- Kafka UI (опционально): `docker compose --profile ui up kafka-ui` → `http://localhost:8081`
- Prometheus метрики: `http://localhost:8080/metrics`

## 📝 Пример: создать уведомление

```bash
curl -X POST http://localhost:8080/api/v1/notifications \
  -H 'Content-Type: application/json' \
  -H 'X-API-Key: dev-key' \
  -H 'Idempotency-Key: 11111111-2222-3333-4444-555555555555' \
  -d '{
    "channel": "sms",
    "priority": "transactional",
    "recipients": ["00000000-0000-0000-0000-000000000001"],
    "payload": {"text": "Hello!"}
  }'
```

История получателя:
```bash
curl -s 'http://localhost:8080/api/v1/recipients/00000000-0000-0000-0000-000000000001/notifications?limit=10' \
  -H 'X-API-Key: dev-key' | python -m json.tool
```

Отмена запланированного:
```bash
curl -X POST http://localhost:8080/api/v1/notifications/$ID/cancel \
  -H 'X-API-Key: dev-key'
# 200 {"status": "cancelled", "previous_status": "queued"}
# 200 {"status": "noop", "previous_status": "cancelled"}  # повтор
# 409 {"error": "invalid_state_transition"}               # уже sent/failed
```

Все запросы и формат ответов — в [`docs/openapi.yaml`](docs/openapi.yaml).
Postman-коллекция для импорта: [`docs/postman-collection.json`](docs/postman-collection.json).

## 📊 Жизненный цикл уведомления

```
queued ─► sent ─► delivered    (success)
   │       │
   │       └► failed ─► notifications.dlq
   │
   └► cancelled                  (IT-8, для scheduled-уведомлений)
```

| Статус | Когда |
|---|---|
| `queued` | Принято в `POST /api/v1/notifications`, запись в БД + outbox |
| `sent` | `NotificationConsumer` доставил провайдеру, получил ack |
| `delivered` | Провайдер подтвердил `POST /api/v1/notifications/{id}/delivered` |
| `failed` | Исчерпаны retry'и, опубликовано в `notifications.dlq` |
| `cancelled` | Отменено через `POST /api/v1/notifications/{id}/cancel` (IT-8) |

## 🪝 Webhook клиенту

При переходе `sent → delivered` сервис асинхронно шлёт POST на
`NOTIFICATIONS_WEBHOOK_URL` (задаётся в `.env`). Подпись HMAC-SHA256
в заголовке `X-Notification-Signature`. Retry при 5xx (exponential
backoff, по умолчанию 2 повтора).

```bash
# .env
NOTIFICATIONS_WEBHOOK_URL=https://client.example.com/hooks/notifications
NOTIFICATIONS_WEBHOOK_SECRET=super-secret-shared-key
NOTIFICATIONS_WEBHOOK_TIMEOUT_SEC=5
NOTIFICATIONS_WEBHOOK_MAX_RETRIES=2
```

Тело callback:
```json
{
  "event": "notification.delivered",
  "timestamp": "2026-01-04T12:00:00+00:00",
  "data": { "id": "...", "status": "delivered", "...": "..." }
}
```

На стороне клиента — проверить подпись:
```python
import hmac, hashlib
expected = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()
if hmac.compare_digest(expected, request.headers["X-Notification-Signature"]):
    # подпись валидна
    ...
```

## 🧩 Jinja-шаблоны

Активируются `NOTIFICATIONS_TEMPLATES_ENABLED=true`. В payload можно
передать Jinja-шаблон, который рендерится в момент создания
уведомления. Два варианта:

```json
// Простой — рендерится в поле "text"
{
  "channel": "sms",
  "priority": "transactional",
  "recipients": ["..."],
  "payload": {
    "_template": "Your code: {{code}}",
    "_context":   {"code": "1234"}
  }
}

// Multi-field — рендерится в subject + text (для email)
{
  "channel": "email",
  "priority": "marketing",
  "recipients": ["..."],
  "payload": {
    "_templates": {
      "subject": "Hi {{name}}",
      "text":    "Welcome to {{product}}!"
    },
    "_context": {"name": "Alice", "product": "VibeIDE"}
  }
}
```

Рендер **до** idempotency-check — два одинаковых шаблона+контекста
дают одинаковый `payload_hash` и второй запрос возвращает cached response.
Защита от `__dunder__` / `__import__` / `eval` / `exec` через regex-фильтр.
`jinja2.StrictUndefined` — отсутствующая переменная = ошибка, не молча string.

## ⚡ Rate limit

Два алгоритма на выбор, переключатель в `.env`:

```bash
# По умолчанию — fixed-window (INCR/EXPIRE). Возможны всплески
# на границах окна.
NOTIFICATIONS_RATE_LIMITER=fixed_window

# Сглаженный rate, без всплесков. Token-bucket через Redis Lua.
NOTIFICATIONS_RATE_LIMITER=token_bucket
```

Параметры:
```bash
NOTIFICATIONS_RATE_LIMIT_RECIPIENT_PER_MIN=10   # на получателя
NOTIFICATIONS_RATE_LIMIT_PROVIDER_PER_SEC=100  # на провайдера
```

`token_bucket` рекомендуется в проде: атомарный refill+acquire в Lua
(1 round-trip), `capacity` — burst, `capacity/window` — sustained rate.

## 🛠 DLQ CLI

Операционный инструмент для инспекции dead-letter queue:

```bash
# Показать последние 10 сообщений в DLQ
python -m app.tools.dlq_cli inspect --limit 10

# Ретрайнуть одно сообщение обратно в основную очередь
python -m app.tools.dlq_cli retry 11111111-2222-3333-4444-555555555555

# Очистить DLQ (DANGEROUS — требует явного --confirm)
python -m app.tools.dlq_cli purge --confirm
```

В проде (Kafka/RabbitMQ) CLI автоматически делегирует к
`kafka-console-consumer` / `rabbitmqadmin`, если брокер не реализует
`peek/get/purge` напрямую.

## ⚙️ Переключение брокера

`NOTIFICATIONS_BROKER` в `src/python/.env`: `kafka` (по умолчанию) или `rabbitmq`.
После смены перезапустите `worker` и `outbox-publisher`:

```bash
docker compose restart worker outbox-publisher
```

Абстракция брокера описана в [ADR-0001](docs/decisions/0001-broker-abstraction.md).

## 🧩 Переключение каналов / провайдеров

```bash
# В src/python/.env:
NOTIFICATIONS_CHANNELS=sms,email,push
NOTIFICATIONS_SMS_PROVIDERS=mock_sms
NOTIFICATIONS_EMAIL_PROVIDERS=mock_email
NOTIFICATIONS_PUSH_PROVIDERS=mock_push
```

По умолчанию — mock-провайдеры. В проде замените на реальные шлюзы
(Twilio / Sendgrid / FCM) — добавьте реализацию `Provider` и
зарегистрируйте через `get_provider()`.

## 🧪 Тесты

```bash
# Только smoke (быстрые, без БД):
python scripts/final_check.py
```

**Текущее покрытие (31/31 зелёные):**
- 5 integration-тестов `tests/integration/test_notification_flow.py`:
  create, full flow create->sent, idempotency, cancel scheduled,
  cancel rejects sent.
- 9 unit-тестов `template_renderer`: single/multi template, pass-through,
  StrictUndefined, forbidden dunder/import.
- 8 unit-тестов `dlq_cli`: inspect/retry/purge и их edge-cases.
- 5 unit-тестов `webhook_dispatcher`: sign, disabled, success+sig,
  retry 5xx, no-retry 4xx.
- 4 unit-теста `rate_limiter_token_bucket`: burst, refill, cap, multi-cost.

Интеграционные тесты подменяют Kafka/Redis на in-memory стабы и
используют SQLite (`DATABASE_URL=sqlite+aiosqlite:///:memory:`) —
проходят без поднятого docker-compose.

## 🐳 Команды

```bash
docker compose up -d              # поднять
docker compose down               # остановить
docker compose down -v            # остановить + удалить тома (БД, брокеры)
docker compose logs -f app        # логи app
docker compose ps                 # статус сервисов
docker compose exec app bash      # зайти в контейнер app
docker compose exec app alembic upgrade head   # миграции
docker compose exec app python -m app.tools.dlq_cli inspect   # DLQ inspect
```

## 📂 Структура

```
.
├── docker-compose.yml             # <- корневой, поднимает src/python
├── README.md                      # <- этот файл
├── docs/
│   ├── tz.md                      # исходное ТЗ
│   ├── architecture.md            # высокоуровневая архитектура
│   ├── roadmap.md                 # прогресс по блокам
│   ├── PROJECT_STATUS.md          # проверяемое состояние
│   ├── env.md                     # реестр всех ENV
│   ├── openapi.yaml               # OpenAPI 3.0
│   ├── postman-collection.json    # Postman 2.1
│   ├── knowledge.md               # база наблюдений
│   └── decisions/
│       ├── 0001-broker-abstraction.md
│       └── 0002-api-versioning.md
├── scripts/
│   └── final_check.py             # валидатор
├── src/
│   ├── python/                    # Python 3.12 / FastAPI (production-ready)
│   └── laravel/                   # PHP 8.3 / Laravel 11 (reference)
└── .github/
    └── workflows/
        └── python-ci.yml          # CI: ruff + pytest + final_check
```

## 🔗 Связанные документы

- [docs/tz.md](docs/tz.md) — исходное ТЗ
- [docs/architecture.md](docs/architecture.md) — диаграммы + слои
- [docs/roadmap.md](docs/roadmap.md) — что сделано / что дальше
- [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) — срез `final_check.py`
- [docs/openapi.yaml](docs/openapi.yaml) — OpenAPI 3.0 спека
- [docs/env.md](docs/env.md) — все ENV с default
- [docs/decisions/0001-broker-abstraction.md](docs/decisions/0001-broker-abstraction.md) — ADR по абстракции брокера
- [docs/decisions/0002-api-versioning.md](docs/decisions/0002-api-versioning.md) — ADR по версионированию API
- [docs/knowledge.md](docs/knowledge.md) — индекс неочевидных наблюдений

## 📐 Версионирование API

URL-versioning: `/api/v{major}/...`. Одновременно активно **2** мажорные
версии (N + N-1). Deprecation period: **6 месяцев**. Deprecated endpoints
возвращают `Deprecation` / `Sunset` HTTP headers (RFC 8594). Подробности —
в [ADR-0002](docs/decisions/0002-api-versioning.md).

## Laravel (опционально)

Laravel-реализация — параллельный трек, идентичный API-контракт. На
момент публикации отстаёт от Python по ряду фич (delivered-webhook,
push-канал, Prometheus-метрики, X-API-Key auth, scheduled_at). См.
[docs/roadmap.md P-блок](docs/roadmap.md).

Запуск:

```bash
cp src/laravel/.env.example src/laravel/.env
cd src/laravel
docker compose up -d
docker compose exec app php artisan migrate --force
docker compose exec app php artisan notifications:dispatch --watch &
docker compose up -d worker
```

Контракт API идентичен Python-стеку. Документация по ENV —
[docs/env.md](docs/env.md), ADR по архитектуре —
[docs/decisions/0001-broker-abstraction.md](docs/decisions/0001-broker-abstraction.md).

## 📜 Лицензия

MIT (см. исходное ТЗ в [docs/tz.md](docs/tz.md)).
