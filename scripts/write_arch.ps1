$path = 'd:\Projects\VibeCode\VibeIDEProjects\projects\NotificationService\docs\architecture.md'
$content = @'
# Архитектура Notification Service

## Цель

Асинхронный микросервис массовой рассылки уведомлений (SMS / Email / Push) с
гарантией доставки (at-least-once + идемпотентность), приоритезацией
транзакционного трафика, и pluggable-архитектурой для брокеров и шлюзов.

## Высокоуровневая схема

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

Контракт API, модель данных, очередь, поведение ретраев и идемпотентности
**идентичны**. Различаются только реализацией. См. `docs/openapi.yaml` и
`docs/decisions/0001-broker-abstraction.md`.

## Слои

### 1. `domain/`
Чистые сущности и value-объекты. Без зависимостей от инфраструктуры.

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

- `NotificationService` — оркестратор: валидация → запись в `notifications` +
  `outbox` в одной транзакции, идемпотентность, приоритезация.
- `IdempotencyService` — Redis `SET ... NX EX` для резервации, JSON для ответа.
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
  3 очереди по приоритету с `x-max-priority`, DLX `notifications.dlx`.

Выбор через `NOTIFICATIONS_BROKER` (kafka | rabbitmq) и `BrokerFactory`.

### 5. `channels/`
Один класс на канал, наследник `BaseChannel`. Конфигурируется списком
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
с настраиваемой задержкой и процентом ошибок. В prod — Twilio / Sendgrid /
FCM, добавляются через `get_provider()` (Python) или DI-binding (Laravel).

## Поток данных

```
1. HTTP POST /api/v1/notifications
   {channel, priority, recipients[], payload}
   + Idempotency-Key: <uuid>

2. IdempotencyKey middleware
   - validate UUID
   - propagate X-Trace-Id

3. NotificationService.create(...)
   DB::transaction {
       foreach recipient:
           INSERT INTO notifications (status='queued')
           INSERT INTO outbox (event_type='notification.created')
   }
   Redis: SET idemp:{key}:reserved <hash> NX EX <ttl>
   Redis: SET idemp:{key}:response <json> EX <ttl>

4. NotificationService.dispatch() — outbox publisher (loop, separate process)
   SELECT FROM outbox WHERE published_at IS NULL LIMIT N
   broker.publish(topic=priority, payload)
   UPDATE outbox SET published_at=now() WHERE id=...

5. NotificationConsumer — long-running worker
   consume(topics=[transactional,critical,marketing])
   foreach message:
       SELECT notification FOR UPDATE
       result = channel.send(notification)   # try provider chain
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
- На Kafka — отдельный топик на приоритет. Consumer-ы могут иметь разные
  `prefetch` / parallelism.
- На RabbitMQ — routing key, `x-max-priority=10` на очередях.
- В **обеих** реализациях transactional идёт отдельной темой/очередью с
  наивысшим приоритетом — обгоняет marketing.

## Идемпотентность (защита от дублей)

Двухуровневая:

1. **HTTP-уровень** — `Idempotency-Key` (UUID) в заголовке. При первом
   запросе резервируется в Redis (`SET ... NX EX`). При повторе с тем же
   ключом возвращается закэшированный ответ. TTL = `NOTIFICATIONS_IDEMPOTENCY_TTL`.
2. **DB-уровень** — `notifications_dedup_uidx` (Laravel, partial unique
   index по `(recipient_id, channel, payload_hash, date_trunc('minute',
   created_at))`). В Python — то же реализуется через `payload_hash` (sha256
   от `channel|sorted(recipients)|payload`) + проверка перед insert.

## Retry / DLQ

- `ExponentialBackoffRetryPolicy`: `max_attempts`, `base_delay_ms`, `max_delay_ms`.
- При каждой неудаче — `attempts++`, `last_error`, `sleep(delay)`, nack(requeue).
- После `max_attempts` — `status='failed'`, публикация в `notifications.dlq`.

## Observability

- Структурное логирование (`LOG_FORMAT=json`):
  - `notification.sent`
  - `notification.provider_failed`
  - `notification.status_changed`
  - `outbox.published`
  - `broker.published`
- `X-Trace-Id` пробрасывается через все слои (HTTP → broker headers → consumer).
- `trace_id` присутствует в каждом лог-сообщении и HTTP-ответе.

## Точки расширения

| Что расширяем | Где точка |
|---|---|
| Новый брокер | `BrokerFactory.register(name, cls)` + реализовать `MessageBroker` |
| Новый канал | Новый класс `BaseChannel`, регистрация в `ChannelRegistry` |
| Новый провайдер | Реализовать `Provider` + `get_provider()` (Python) / DI-binding (Laravel) |
| Новая стратегия retry | Реализовать `RetryPolicy` |
| Новый idempotency store | Реализовать `IdempotencyStore` |
| Новая метрика | Точка в `NotificationService.dispatch()` / `NotificationConsumer` |

## Тестирование

- **Unit** — domain-объекты, retry-policy, идемпотентность. Без поднятия
  инфраструктуры.
- **Integration** — полный цикл `service.create() → outbox → broker →
  consumer → status='sent'`. Брокер подменяется `InMemoryBroker` /
  `InMemoryMessageBroker` (одна и та же семантика для обоих стеков).
- **E2E** — `docker compose up`, ручные `curl` из README.

## Известные ограничения

1. **Exactly-once на уровне бизнес-логики** — частично. Двухуровневая
   идемпотентность защищает от дублей на стороне сервиса, но провайдер может
   отправить одно сообщение дважды при своём сбое. Для строгого exactly-once
   нужен callback/webhook от провайдера и финальный переход в `delivered`
   по этому событию.
2. **Rate-limit на получателя** — Redis fixed-window, может пропускать пики
   на границах окна. Для строгого лимита — token-bucket через Lua-скрипт.
3. **Push-канал** — не реализован, только stub в ENV. Контракт готов,
   провайдер FCM/SberPush добавляется за 30 минут.
4. **Темплейты** — `NOTIFICATIONS_TEMPLATES_ENABLED=false`. Поддержка
   Jinja-шаблонов в `payload` — следующая итерация.
'@
[System.IO.File]::WriteAllText($path, $content, [System.Text.UTF8Encoding]::new($false))
Write-Host ("wrote {0} ({1} bytes)" -f $path, $content.Length)
