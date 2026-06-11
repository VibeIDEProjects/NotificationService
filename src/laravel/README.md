# Notification Service — Laravel

PHP 8.3 / Laravel 11 реализация микросервиса уведомлений. Контракт API — общий с FastAPI-реализацией
(`src/python/`), см. [`docs/openapi.yaml`](../../docs/openapi.yaml).

## 🚀 Быстрый старт

```bash
# 1. Поднять всё окружение
docker compose up -d

# 2. Дождаться старта (10-15 сек), затем миграции
docker compose exec app php artisan migrate --force

# 3. Запустить outbox-публишер (в отдельном терминале)
docker compose exec app php artisan notifications:dispatch --watch

# 4. Запустить consumer
docker compose up worker

# 5. Создать уведомление
curl -X POST http://localhost:8080/api/v1/notifications \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: 11111111-2222-3333-4444-555555555555' \
  -d '{
    "channel":"sms",
    "priority":"transactional",
    "recipients":["00000000-0000-0000-0000-000000000001"],
    "payload":{"text":"Hello!"}
  }'

# 6. История получателя
curl http://localhost:8080/api/v1/recipients/00000000-0000-0000-0000-000000000001/notifications
```

## ⚙️ Переключение брокера

`NOTIFICATIONS_BROKER` в `.env`:

```bash
# Kafka
NOTIFICATIONS_BROKER=kafka
KAFKA_BROKERS=kafka:9092

# RabbitMQ
NOTIFICATIONS_BROKER=rabbitmq
RABBITMQ_HOST=rabbitmq
```

Перезапустите `worker` и `app` после смены.

## 🧩 Переключение каналов / провайдеров

`NOTIFICATIONS_CHANNELS` (csv) и `NOTIFICATIONS_<CHANNEL>_PROVIDERS` (csv) в `.env`:

```bash
# Только email через Sendgrid
NOTIFICATIONS_CHANNELS=email
NOTIFICATIONS_EMAIL_PROVIDERS=mock_email,sendgrid

# Все три канала
NOTIFICATIONS_CHANNELS=sms,email,push
NOTIFICATIONS_SMS_PROVIDERS=mock_sms,twilio
NOTIFICATIONS_EMAIL_PROVIDERS=mock_email,sendgrid
NOTIFICATIONS_PUSH_PROVIDERS=mock_push,fcm
```

Добавление нового провайдера:
1. Реализуйте `App\Contracts\Provider`.
2. Забиндите его в `NotificationServiceProvider::register()` под именем
   `notifications.providers.<channel>.<name>`.
3. Добавьте имя в `NOTIFICATIONS_<CHANNEL>_PROVIDERS`.

## 🧪 Тесты

```bash
# Unit
make test-unit

# Integration (требуется поднятое окружение)
make test-integration

# Все
make test
```

## 📂 Структура

```
src/laravel/
├── app/
│   ├── Domain/              # Status, Priority, Notification, ProviderException
│   ├── Contracts/           # MessageBroker, Channel, Provider, IdempotencyStore, ...
│   ├── Services/
│   │   ├── Brokers/         # KafkaBroker, RabbitMqBroker, BrokerFactory
│   │   ├── Channels/        # BaseChannel, SmsChannel, EmailChannel, ChannelRegistry
│   │   ├── Providers/       # MockSmsProvider, MockEmailProvider
│   │   ├── IdempotencyService.php
│   │   ├── NotificationService.php
│   │   ├── RedisRateLimiter.php
│   │   ├── ExponentialBackoffRetryPolicy.php
│   │   └── DefaultPriorityResolver.php
│   ├── Workers/             # NotificationConsumer
│   ├── Http/
│   │   ├── Controllers/     # NotificationController, RecipientController, HealthController
│   │   └── Middleware/      # IdempotencyKey
│   ├── Console/Commands/    # ConsumeNotificationsCommand, DispatchOutboxCommand
│   └── Providers/           # NotificationServiceProvider
├── bootstrap/
├── config/notifications.php
├── database/migrations/
├── public/index.php
├── routes/api.php
├── tests/
│   ├── Unit/
│   ├── Integration/
│   └── Support/InMemoryBroker.php
├── Dockerfile
├── docker-compose.yml
├── docker/nginx.conf
├── composer.json
├── phpunit.xml
├── Makefile
└── .env.example
```

## 🔗 Связанные документы

- [ТЗ](../../docs/tz.md)
- [Roadmap](../../docs/roadmap.md)
- [Architecture](../../docs/architecture.md)
- [OpenAPI](../../docs/openapi.yaml)
- [Env-реестр](../../docs/env.md)
- [ADR-0001: Broker abstraction](../../docs/decisions/0001-broker-abstraction.md)
