# Notification Service - Python

Python 3.12 / FastAPI реализация микросервиса уведомлений. Контракт API - общий с Laravel-реализацией
(`src/laravel/`), см. [`docs/openapi.yaml`](../../docs/openapi.yaml).

## Quick start

```bash
docker compose up -d
docker compose exec app alembic upgrade head
docker compose up outbox-publisher
docker compose up worker

curl -X POST http://localhost:8080/api/v1/notifications \
  -H \'Content-Type: application/json\' \
  -H \'Idempotency-Key: 11111111-2222-3333-4444-555555555555\' \
  -d \'{
    "channel":"sms",
    "priority":"transactional",
    "recipients":["00000000-0000-0000-0000-000000000001"],
    "payload":{"text":"Hello!"}
  }\'
```

## Switch broker

`NOTIFICATIONS_BROKER` в `.env`: `kafka` или `rabbitmq`.

## Switch channels/providers

`NOTIFICATIONS_CHANNELS` (csv) и `NOTIFICATIONS_<CHANNEL>_PROVIDERS` (csv) в `.env`.

## Tests

```bash
make test-unit
make test-integration
make test
```

См. полную документацию в `docs/architecture.md` и `docs/decisions/`.
