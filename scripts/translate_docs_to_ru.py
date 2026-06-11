"""
Перевод документации docs/ на русский язык.

Стратегия записи (см. docs/knowledge.md):
- используем pathlib.Path.write_text с encoding="utf-8" — надёжно для файлов > 5 КБ
  и без проблем с кодировкой на Windows.

Что НЕ переводим (ASCII-only / уже на русском):
- docs/knowledge.md — уже на русском
- docs/openapi.yaml — ASCII-only (PyYAML не съест кириллицу на Windows)
- docs/postman-collection.json — ASCII-only

Что переводим:
- docs/architecture.md
- docs/decisions/0001-broker-abstraction.md
- docs/env.md (только столбец Purpose)
- docs/roadmap.md
- docs/tz.md (довести до полностью русского)
"""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


# --------------------------------------------------------------------------- #
# 1. docs/architecture.md
# --------------------------------------------------------------------------- #
ARCHITECTURE_MD = r"""# Архитектура: Notification Service

## Цель

Асинхронный микросервис массовых уведомлений (SMS / Email / Push) с
гарантиями доставки (at-least-once + идемпотентность), приоритезацией
транзакционного трафика и подключаемой архитектурой брокеров и шлюзов.

## Высокоуровневая диаграмма

```
                                   +----------------+
   Client -->  POST /api/v1/       |  Notification  |
              notifications  ----> |    Service     |
                                   +-------+--------+
                                           |
                                  (transactional commit)
                                           |
                                           v
              +-----------+   +-------+   +---------+   +-----------+
              |  Postgres |   | Outbox|   |  Redis  |   |  Broker   |
              | (state)   |   | table |   | (idemp, |   | (Kafka/   |
              |           |   |       |   |  rate)  |   |  RabbitMQ)|
              +-----------+   +---+---+   +---------+   +-----+-----+
                                    |                          |
                                    v                          v
                          +---------+----------+       +--------+--------+
                          | Outbox publisher   |       |   Consumer     |
                          | (dispatch loop)    |       | (worker)       |
                          +--------------------+       +--------+--------+
                                                               |
                                                               v
                                                  +-------------------------+
                                                  |   Channel (sms/email/  |
                                                  |   push) -> Provider     |
                                                  |   chain (mock/real)    |
                                                  +-------------------------+
```

## Две реализации, один контракт

| Реализация | Стек | Папка |
|---|---|---|
| Laravel | PHP 8.3 / Laravel 11 / Eloquent / PDO | `src/laravel/` |
| Python | Python 3.12 / FastAPI / SQLAlchemy (async) | `src/python/` |

API-контракт, модель данных, очередь, ретраи и поведение идемпотентности
**идентичны**. См. `docs/openapi.yaml` и
`docs/decisions/0001-broker-abstraction.md`.

## Слои

### 1. `domain/`
Чистые сущности и value-объекты. Без инфраструктурных зависимостей.

- `Status` (Queued / Sent / Delivered / Failed) + правила переходов
- `Priority` (Transactional / Critical / Marketing) + вес
- `Notification` (Pydantic в Python, plain DTO в Laravel)
- `ProviderException`

### 2. `contracts/`
Protocol-классы / PHP-интерфейсы. Точки расширения.

- `MessageBroker` — Kafka / RabbitMQ
- `Channel` + `DispatchResult` — sms / email / push
- `Provider` — Twilio / Sendgrid / FCM / mock
- `IdempotencyStore` — Redis (Laravel) / Redis (Python)
- `PriorityResolver`, `RetryPolicy`, `RateLimiter`

### 3. `services/`
Реализации контрактов.

- `NotificationService` — оркестратор: валидация -> запись в `notifications`
  и `outbox` в одной транзакции, идемпотентность, приоритезация.
- `IdempotencyService` — Redis `SET ... NX EX` для резервирования, JSON
  для ответа.
- `ExponentialBackoffRetryPolicy` — `delay = min(max, base * 2^(n-1))`.
- `DefaultPriorityResolver` — `topic = {prefix}.{priority}`.
- `RedisRateLimiter` — fixed-window INCR/EXPIRE.
- `NotificationConsumer` (worker) — читает из брокера, вызывает `Channel`,
  обновляет статус, ретраит или отправляет в DLQ.

### 4. `brokers/`
Реализации `MessageBroker` под разные транспорты. Идентичный интерфейс.

- **Kafka (aiokafka / mateusjunges/laravel-kafka)** — топики
  `notifications.{priority}`, `notifications.dlq`. Auto-create.
- **RabbitMQ (aio-pika / php-amqplib)** — exchange `notifications` (topic),
  3 очереди на приоритет с `x-max-priority`, DLX `notifications.dlx`.

Выбирается через `NOTIFICATIONS_BROKER` (kafka | rabbitmq) и `BrokerFactory`.

### 5. `channels/`
Один класс на канал, наследует `BaseChannel`. Конфигурируется списком
провайдеров из ENV.

```
BaseChannel.send(notification):
    for provider in chain:
        try: return DispatchResult.ok(provider.name(), provider.send(notification))
        except ProviderException: log.warning; continue
    return DispatchResult.fail(last_error)
```

### 6. `providers/`
Тонкие обёртки над шлюзами. В dev — `MockSmsProvider`, `MockEmailProvider`
с настраиваемой задержкой и уровнем ошибок. В prod — Twilio / Sendgrid /
FCM, регистрируются через `get_provider()` (Python) или DI-binding (Laravel).

## Поток данных

```
1. HTTP POST /api/v1/notifications
   {channel, priority, recipients[], payload}
   + Idempotency-Key: <uuid>

2. Middleware IdempotencyKey
   - валидирует UUID
   - пробрасывает X-Trace-Id

3. NotificationService.create(...)
   DB::transaction {
       foreach recipient:
           INSERT INTO notifications (status='queued')
           INSERT INTO outbox (event_type='notification.created')
   }
   Redis: SET idemp:{key}:reserved <hash> NX EX <ttl>
   Redis: SET idemp:{key}:response <json> EX <ttl>

4. NotificationService.dispatch() — outbox publisher (цикл, отдельный процесс)
   SELECT FROM outbox WHERE published_at IS NULL LIMIT N
   broker.publish(topic=priority, payload)
   UPDATE outbox SET published_at=now() WHERE id=...

5. NotificationConsumer — long-running worker
   consume(topics=[transactional,critical,marketing])
   foreach message:
       SELECT notification FOR UPDATE
       result = channel.send(notification)   # перебор цепочки провайдеров
       if success: UPDATE status='sent', provider, sent_at
                  INSERT notification_status_history
       if fail and should_give_up(attempts): UPDATE status='failed'
                                              broker.publish('dlq', payload)
       else: UPDATE attempts++; sleep(delay); nack(requeue=true)

6. GET /api/v1/recipients/{id}/notifications
   SELECT FROM notifications WHERE recipient_id=?
   [+ фильтры status, channel, priority]
   [+ пагинация limit/offset]
   return {recipient_id, total, items[]}
```

## Приоритезация

- 3 приоритета: `transactional` (100), `critical` (50), `marketing` (10).
- Kafka: отдельный топик на приоритет. Консьюмеры могут использовать разные
  `prefetch` / настройки параллелизма.
- RabbitMQ: routing key, `x-max-priority=10` на очередях.
- В **обоих** реализациях транзакционный трафик идёт в отдельном топике/очереди
  с максимальным параллелизмом и обгоняет marketing.

## Идемпотентность (защита от дубликатов)

Двухуровневая:

1. **На уровне HTTP** — заголовок `Idempotency-Key` (UUID). На первом запросе
   ключ резервируется в Redis (`SET ... NX EX`). На повторе с тем же ключом
   возвращается закэшированный ответ. TTL = `NOTIFICATIONS_IDEMPOTENCY_TTL`.
2. **На уровне БД** — `notifications_dedup_uidx` (Laravel, частичный
   уникальный индекс на `(recipient_id, channel, payload_hash,
   date_trunc('minute', created_at))`). В Python тот же эффект достигается
   через `payload_hash` (sha256 от `channel|sorted(recipients)|payload`)
   и pre-insert проверку.

## Retry / DLQ

- `ExponentialBackoffRetryPolicy`: `max_attempts`, `base_delay_ms`,
  `max_delay_ms`.
- На каждой неудаче: `attempts++`, `last_error`, `sleep(delay)`, nack(requeue).
- После `max_attempts`: `status='failed'`, публикация в `notifications.dlq`.

## Наблюдаемость

- Структурное логирование (`LOG_FORMAT=json`):
  - `notification.sent`
  - `notification.provider_failed`
  - `notification.status_changed`
  - `outbox.published`
  - `broker.published`
- `X-Trace-Id` пробрасывается через все слои (HTTP -> заголовки брокера ->
  consumer).
- `trace_id` присутствует в каждом лог-сообщении и HTTP-ответе.

## Точки расширения

| Что расширяем | Где |
|---|---|
| Новый брокер | `BrokerFactory.register(name, cls)` + реализовать `MessageBroker` |
| Новый канал | Новый подкласс `BaseChannel`, регистрация в `ChannelRegistry` |
| Новый провайдер | Реализовать `Provider` + `get_provider()` (Python) / DI-binding (Laravel) |
| Новая стратегия ретраев | Реализовать `RetryPolicy` |
| Новое хранилище идемпотентности | Реализовать `IdempotencyStore` |
| Новая метрика | Подцепить к `NotificationService.dispatch()` / `NotificationConsumer` |

## Тестирование

- **Unit** — domain-объекты, retry policy, идемпотентность. Без инфраструктуры.
- **Integration** — полный цикл `service.create() -> outbox -> broker ->
  consumer -> status='sent'`. Брокер заменяется на `InMemoryBroker` /
  `InMemoryMessageBroker` (одинаковая семантика для обоих стеков).
- **E2E** — `docker compose up`, ручной `curl` из README.

## Известные ограничения

1. **Exactly-once на бизнес-уровне** — частично. Двухуровневая
   идемпотентность защищает от дублей на стороне сервиса, но провайдер
   может отправить то же сообщение дважды по собственной ошибке. Для
   строгого exactly-once нужен callback/webhook от провайдера, и финальный
   переход `delivered` должен управляться этим событием.
2. **Rate limit на получателя** — Redis fixed-window, возможны всплески
   на границах окна. Для строгих лимитов — token-bucket через Lua-скрипт.
3. **Push-канал** — не реализован, только заглушка в ENV. Контракт готов;
   FCM/SberPush-провайдер добавляется за 30 минут.
4. **Шаблоны** — `NOTIFICATIONS_TEMPLATES_ENABLED=false`. Поддержка
   Jinja-шаблонов в `payload` — следующая итерация.
"""


# --------------------------------------------------------------------------- #
# 2. docs/decisions/0001-broker-abstraction.md
# --------------------------------------------------------------------------- #
BROKER_ADR_MD = r"""# ADR-0001: Абстракция брокера (Kafka / RabbitMQ)

- **Status:** Accepted
- **Date:** 2026-01-01
- **Deciders:** команда Notification Service

## Контекст

ТЗ допускает Kafka или RabbitMQ в качестве брокера сообщений. Реальные
нагрузки потребуют:

- Миграцию между брокерами (например, с managed RabbitMQ на managed Kafka
  по мере роста объёмов).
- Тестирование без запущенного брокера (`InMemoryBroker`).
- Возможность использовать брокероспецифичные фичи (приоритеты в RabbitMQ,
  партиционирование в Kafka).

Прямая привязка к одному брокеру (Kafka SDK) или к другому (php-amqplib /
aiokafka против aio-pika) делает миграцию дорогой.

## Решение

Вводится контракт `MessageBroker` с тремя методами:

```python
class MessageBroker(Protocol):
    def publish(self, topic, payload, headers=None) -> None: ...
    def consume(self, topics, handler) -> None: ...
    def ack(self, topic, message_id) -> None: ...
    def nack(self, topic, message_id, requeue=False) -> None: ...
```

Реализации: `KafkaBroker`, `RabbitMqBroker`. Выбор делает
`BrokerFactory.make(name)` из `NOTIFICATIONS_BROKER`.

**Все** остальные слои (NotificationService, NotificationConsumer, channels,
providers) работают только через контракт — без прямого импорта Kafka/AMQP
библиотек.

## Топики / routing

Идентичная семантика:

- Kafka: `notifications.{priority}` + `notifications.dlq`
- RabbitMQ: exchange `notifications` (topic) + routing key = priority
  + DLX `notifications.dlx`

3 приоритета = 3 топика/очереди: `transactional`, `critical`, `marketing`.
Transactional всегда выделен в отдельный и имеет максимальный параллелизм.

## Последствия

### Положительные

- **Тестируемость** — `InMemoryBroker` подменяет брокер в интеграционных
  тестах. Тесты отрабатывают <1 сек без поднятия контейнеров.
- **Миграция** — переключение брокера — одна строка в `.env`
  (`NOTIFICATIONS_BROKER`), перезапуск `worker` и `app`. Без изменений
  бизнес-логики.
- **Симметрия** — Laravel и Python имеют идентичный контракт; одна и та
  же OpenAPI-спека, одна и та же карта топиков.
- **Расширяемость** — добавление нового брокера (NATS, Pulsar, AWS SQS)
  требует только реализовать `MessageBroker` + зарегистрировать в фабрике.

### Отрицательные

- **API наименьшего общего знаменателя** — мы не используем
  брокероспецифичные фичи (например, compacted topics в Kafka, quorum
  queues в RabbitMQ). Доступ к ним — через `headers` или escape hatch
  в реализации.
- **Слабая гарантия доставки через контракт** — `ack`/`nack` в текущей
  Kafka-реализации — no-op (используется auto-commit после handler). Для
  строгого exactly-once нужен `send_to_transaction` / ручной commit, что
  выходит за рамки MVP.
- **Два разных стека отладки** — `kafka-console-consumer` против
  `rabbitmqctl list_queues` — разные инструменты для разных брокеров.

### Риски

- **Дрейф контракта** — при добавлении новых методов в `MessageBroker`
  нужно одновременно обновлять обе реализации. Митигируется тем, что
  тесты `InMemoryBroker` пишутся один раз и прогоняются в обоих стеках.
-