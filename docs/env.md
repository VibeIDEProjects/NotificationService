# Реестр переменных окружения

Единый источник правды для обеих реализаций (Laravel + Python). Все
переменные опциональны — заданы разумные defaults. См. `.env.example`
в каждой реализации.

## App

| ENV | Default | Назначение |
|---|---|---|
| `APP_NAME` | `NotificationService` | Имя в логах / openapi |
| `APP_ENV` | `local` | `local` / `dev` / `staging` / `prod` |
| `APP_PORT` | `8080` | HTTP-порт |
| `LOG_LEVEL` | `info` | `debug` / `info` / `warning` / `error` |
| `LOG_FORMAT` | `json` | `json` / `text` |

## Database (PostgreSQL)

| ENV | Default | Назначение |
|---|---|---|
| `DB_HOST` | `postgres` | Хост Postgres |
| `DB_PORT` | `5432` | Порт |
| `DB_NAME` | `notifications` | БД |
| `DB_USER` | `notifications` | Пользователь |
| `DB_PASSWORD` | `notifications` | Пароль |
| `DATABASE_URL` | `postgres://.../notifications` | Полная строка подключения (использует Python) |

## Redis

| ENV | Default | Назначение |
|---|---|---|
| `REDIS_HOST` | `redis` | |
| `REDIS_PORT` | `6379` | |
| `REDIS_PASSWORD` | `` | Пусто = без авторизации |
| `REDIS_DB` | `0` | Номер логической БД |

## Kafka

| ENV | Default | Назначение |
|---|---|---|
| `KAFKA_BROKERS` | `kafka:9092` | CSV-брокеры |
| `KAFKA_CLIENT_ID` | `notification-service` | Идентификатор Producer / Consumer |
| `KAFKA_CONSUMER_GROUP` | `notification-service` | Группа консьюмеров |
| `KAFKA_SECURITY_PROTOCOL` | `PLAINTEXT` | `PLAINTEXT` / `SASL_SSL` |
| `KAFKA_SASL_USERNAME` | `` | для SASL |
| `KAFKA_SASL_PASSWORD` | `` | для SASL |

## RabbitMQ

| ENV | Default | Назначение |
|---|---|---|
| `RABBITMQ_HOST` | `rabbitmq` | |
| `RABBITMQ_PORT` | `5672` | AMQP |
| `RABBITMQ_USER` | `notifications` | |
| `RABBITMQ_PASSWORD` | `notifications` | |
| `RABBITMQ_VHOST` | `/` | |
| `RABBITMQ_EXCHANGE` | `notifications` | Topic exchange |
| `RABBITMQ_DLX` | `notifications.dlx` | Dead-letter exchange |

## Auth (D-3)

API-key через заголовок `X-API-Key`. По умолчанию **выключено**, чтобы
не ломать локальный dev / docker-compose. В проде выставляется
`NOTIFICATIONS_AUTH_ENABLED=true` и заполняется
`NOTIFICATIONS_API_KEYS`. Health-эндпоинты (`/health/live`,
`/health/ready`) и `/metrics` исключены из проверки (k8s probes +
Prometheus scrape).

| ENV | Default | Назначение |
|---|---|---|
| `NOTIFICATIONS_AUTH_ENABLED` | `false` | Включить проверку `X-API-Key` |
| `NOTIFICATIONS_API_KEYS` | `` | CSV допустимых ключей |
| `NOTIFICATIONS_AUTH_EXCLUDED_PATHS` | `/health/live,/health/ready,/metrics` | CSV путей, пропускаемых без ключа |

## Точки расширения

| ENV | Default | Назначение |
|---|---|---|
| `NOTIFICATIONS_BROKER` | `kafka` | `kafka` / `rabbitmq` |
| `NOTIFICATIONS_CHANNELS` | `sms,email` | CSV активных каналов (для IT-2 добавьте `push`) |
| `NOTIFICATIONS_SMS_PROVIDERS` | `mock_sms` | CSV провайдеров в порядке fallback |
| `NOTIFICATIONS_EMAIL_PROVIDERS` | `mock_email` | CSV провайдеров в порядке fallback |
| `NOTIFICATIONS_PUSH_PROVIDERS` | `mock_push` | CSV провайдеров в порядке fallback (IT-2) |
| `NOTIFICATIONS_TEMPLATES_ENABLED` | `false` | Зарезервировано (Jinja-шаблоны) |

## Приоритеты и параллелизм

| ENV | Default | Назначение |
|---|---|---|
| `NOTIFICATIONS_DEFAULT_PRIORITY` | `marketing` | Если клиент не указал |
| `NOTIFICATIONS_TOPIC_PREFIX` | `notifications` | Префикс топика / exchange |
| `NOTIFICATIONS_TRANSACTIONAL_PARALLEL` | `8` | Подсказка для пула консьюмеров |
| `NOTIFICATIONS_CRITICAL_PARALLEL` | `4` | |
| `NOTIFICATIONS_MARKETING_PARALLEL` | `2` | |

## Retry / DLQ

| ENV | Default | Назначение |
|---|---|---|
| `NOTIFICATIONS_RETRY_MAX_ATTEMPTS` | `5` | |
| `NOTIFICATIONS_RETRY_BASE_DELAY_MS` | `500` | |
| `NOTIFICATIONS_RETRY_MAX_DELAY_MS` | `60000` | |
| `NOTIFICATIONS_DLQ_TOPIC` | `notifications.dlq` | Топик / routing-key для DLQ |

## Идемпотентность

| ENV | Default | Назначение |
|---|---|---|
| `NOTIFICATIONS_IDEMPOTENCY_TTL` | `86400` | TTL резерва/ответа (сек) |
| `NOTIFICATIONS_IDEMPOTENCY_KEY_REQUIRED` | `false` | Требовать заголовок (если `true` — 400 без ключа) |
| `NOTIFICATIONS_DEDUP_WINDOW_SEC` | `300` | Окно дедупликации (5 минут) |

## Rate limit

| ENV | Default | Назначение |
|---|---|---|
| `NOTIFICATIONS_RATE_LIMIT_ENABLED` | `true` | |
| `NOTIFICATIONS_RATE_LIMIT_RECIPIENT_PER_MIN` | `10` | На получателя |
| `NOTIFICATIONS_RATE_LIMIT_PROVIDER_PER_SEC` | `100` | На провайдера |

## Наблюдаемость (IT-4)

Эндпоинт `GET /metrics` в формате Prometheus exposition
(`text/plain; version=0.0.4`). Подключается только если
`NOTIFICATIONS_METRICS_ENABLED=true`. По умолчанию `/metrics`
исключён из `X-API-Key` проверки (k8s `serviceMonitor` scrape).

Метрики домена:

| Имя | Тип | Метки | Назначение |
|---|---|---|---|
| `notifications_created_total` | Counter | `channel`, `priority`, `replay` | Принимаемые `POST /api/v1/notifications` |
| `outbox_published_total` | Counter | `priority`, `result` (`ok`/`error`) | Публикации `dispatch()` |
| `notifications_sent_total` | Counter | `channel`, `provider` | Доставлено провайдеру |
| `notifications_failed_total` | Counter | `channel`, `provider`, `reason` | `provider_error` / `gave_up` |
| `notifications_dedup_total` | Counter | `channel` | D-2: дубль по `provider_message_id` |
| `provider_send_duration_seconds` | Histogram | `channel`, `provider` | Время `channel.send()` |

| ENV | Default | Назначение |
|---|---|---|
| `NOTIFICATIONS_METRICS_ENABLED` | `true` | Включить `GET /metrics` |
| `NOTIFICATIONS_METRICS_PORT` | `9090` | Порт Prometheus (когда выделен) |

## Mock-провайдеры (только dev)

| ENV | Default | Назначение |
|---|---|---|
| `MOCK_SMS_LATENCY_MS` | `50` | Имитируемая задержка |
| `MOCK_SMS_ERROR_RATE` | `0` | Доля ошибок (0..1) |
| `MOCK_EMAIL_LATENCY_MS` | `80` | |
| `MOCK_EMAIL_ERROR_RATE` | `0` | |
| `MOCK_PUSH_LATENCY_MS` | `60` | IT-2 |
| `MOCK_PUSH_ERROR_RATE` | `0` | IT-2 |

## Webhook исходящий (IT-3)

| ENV | Default | Назначение |
|---|---|---|
| `NOTIFICATIONS_WEBHOOK_URL` | `` | URL клиента для callback. Пусто = webhook выключен (no-op). |
| `NOTIFICATIONS_WEBHOOK_SECRET` | `` | HMAC-SHA256-секрет. Пусто = подпись не отправляется (не рекомендуется в проде). |
| `NOTIFICATIONS_WEBHOOK_TIMEOUT_SEC` | `5` | Таймаут одного HTTP-вызова. |
| `NOTIFICATIONS_WEBHOOK_MAX_RETRIES` | `2` | Повторов при 5xx / network error (всего 1 + N попыток). |
| `NOTIFICATIONS_WEBHOOK_RETRY_BASE_DELAY_MS` | `500` | Базовый delay для exponential backoff. |
| `NOTIFICATIONS_WEBHOOK_RETRY_MAX_DELAY_MS` | `10000` | Потолок delay. |

Событие отправляется при терминальных переходах (`sent -> delivered`).
Тело: `{"event": "...", "timestamp": "...", "data": {...}}`.
Заголовки: `X-Notification-Signature: <hex-hmac-sha256(secret, body)>`,
`X-Notification-Timestamp: <iso8601>`.

## Rate limit (IT-7)

| ENV | Default | Назначение |
|---|---|---|
| `NOTIFICATIONS_RATE_LIMITER` | `fixed_window` | Алгоритм: `fixed_window` (INCR/EXPIRE, default) или `token_bucket` (Lua, сглаженный rate). |

Token-bucket не имеет всплесков на границах окна, разрешает burst до `capacity`
токенов, затем refill `capacity / window_seconds` токенов/сек.

