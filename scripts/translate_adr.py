"""Перевод docs/decisions/0001-broker-abstraction.md на русский."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
TARGET = ROOT / "docs" / "decisions" / "0001-broker-abstraction.md"

CONTENT = r"""# ADR-0001: Абстракция брокера (Kafka / RabbitMQ)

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
- **Случайное зацепление** — легко «протащить» брокероспецифичный тип
  через envelope. Сейчас `MessageEnvelope` намеренно абстрактен
  (`broker`, `topic`, `message_id`, `headers`, `payload`, `raw`).

## Рассмотренные альтернативы

1. **Только Kafka** — проще, но теряем гибкость. RabbitMQ даёт более
   простую операционную модель для команд, незнакомых с Kafka.
2. **Только RabbitMQ** — проще в эксплуатации, но не масштабируется
   линейно на высокий RPS (партиции топиков в Kafka дают более
   предсказуемый throughput).
3. **Прямая интеграция через адаптер в каждом сервисе** — оверинжиниринг,
   дублирование кода.

## Примечания

См. также:
- `src/laravel/app/Services/Brokers/` — реализации
- `src/python/app/services/brokers/` — реализации
- `src/python/tests/support/in_memory_broker.py` — фейк для тестов
"""


def main() -> None:
    TARGET.write_text(CONTENT, encoding="utf-8")
    size = TARGET.stat().st_size
    print(f"OK: {TARGET} ({size} bytes)")


if __name__ == "__main__":
    main()
