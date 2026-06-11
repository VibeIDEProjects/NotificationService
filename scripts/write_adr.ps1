$path = 'd:\Projects\VibeCode\VibeIDEProjects\projects\NotificationService\docs\decisions\0001-broker-abstraction.md'
$content = @'
# ADR-0001: Broker abstraction (Kafka / RabbitMQ)

- **Status:** Accepted
- **Date:** 2026-01-01
- **Deciders:** Notification Service team

## Context

ТЗ допускает Kafka или RabbitMQ как брокер сообщений. Реальные нагрузки
потребуют:

- Миграцию между брокерами (например, с managed RabbitMQ на managed Kafka
  при росте объёма).
- Тестирование без поднятого брокера (`InMemoryBroker`).
- Возможность использовать специфические фичи брокеров (приоритеты
  RabbitMQ, партиционирование Kafka).

Прямая привязка к одному брокеру (Kafka SDK) или другому (php-amqplib /
aiokafka vs aio-pika) сделает миграцию дорогой.

## Decision

Введён контракт `MessageBroker` с тремя методами:

```python
class MessageBroker(Protocol):
    def publish(self, topic, payload, headers=None) -> None: ...
    def consume(self, topics, handler) -> None: ...
    def ack(self, topic, message_id) -> None: ...
    def nack(self, topic, message_id, requeue=False) -> None: ...
```

Реализации: `KafkaBroker`, `RabbitMqBroker`. Выбор — фабрикой
`BrokerFactory.make(name)` по `NOTIFICATIONS_BROKER`.

**Все** остальные слои (NotificationService, NotificationConsumer, каналы,
провайдеры) работают только через контракт — без прямого импорта
библиотек Kafka/AMQP.

## Топики / routing

Идентичная семантика:

- Kafka: `notifications.{priority}` + `notifications.dlq`
- RabbitMQ: exchange `notifications` (topic) + routing key = priority
  + DLX `notifications.dlx`

3 приоритета = 3 топика/очереди: `transactional`, `critical`, `marketing`.
Transactional всегда отдельный и с наивысшим parallelism.

## Consequences

### Positive

- **Тестируемость** — `InMemoryBroker` подменяет брокер в integration
  тестах. Тесты работают в <1 сек без поднятия контейнеров.
- **Миграция** — смена брокера = одна строка в `.env` (`NOTIFICATIONS_BROKER`),
  перезапуск `worker` и `app`. Никаких изменений в бизнес-логике.
- **Symmetry** — Laravel и Python имеют идентичный контракт; одна и та же
  OpenAPI-спецификация, одна и та же карта топиков.
- **Плагиабельность** — добавление нового брокера (NATS, Pulsar, AWS SQS)
  требует только реализации `MessageBroker` + регистрации в фабрике.

### Negative

- **Общий знаменатель API** — мы не используем специфические фичи брокеров
  (например, compacted topics в Kafka, quorum queues в RabbitMQ). Доступ
  к ним — через `headers` или escape-hatch в реализации.
- **Слабая гарантия доставки через контракт** — `ack`/`nack` в текущей
  реализации `no-op` для Kafka (используется auto-commit после handler).
  Для строгого exactly-once нужно использовать `send_to_transaction` /
  manual commit, что выходит за рамки MVP.
- **Два разных стека отладки** — `kafka-console-consumer` vs
  `rabbitmqctl list_queues` — разные тулы для разных брокеров.

### Risks

- **Дрейф контракта** — при добавлении новых методов в `MessageBroker`
  нужно обновить обе реализации одновременно. Mitigated: тесты на
  `InMemoryBroker` пишут один раз, запускаются в обоих стеках.
- **Непреднамеренная зависимость** — легко «протащить» специфический тип
  в envelope. Сейчас `MessageEnvelope` явно абстрактный (`broker`, `topic`,
  `message_id`, `headers`, `payload`, `raw`).

## Alternatives Considered

1. **Только Kafka** — проще, но теряем гибкость. RabbitMQ даёт более
   простой operational model для команд, не привыкших к Kafka.
2. **Только RabbitMQ** — проще в оперейшене, но не масштабируется линейно
   на высокие RPS (топик-партиции Kafka дают более предсказуемый throughput).
3. **Прямая интеграция через адаптер в каждом сервисе** — переусложнение,
   дублирование кода.

## Notes

См. также:
- `src/laravel/app/Services/Brokers/` — реализации
- `src/python/app/services/brokers/` — реализации
- `src/python/tests/support/in_memory_broker.py` — фейк для тестов
'@
[System.IO.File]::WriteAllText($path, $content, [System.Text.UTF8Encoding]::new($false))
Write-Host ("wrote {0} ({1} bytes)" -f $path, $content.Length)
