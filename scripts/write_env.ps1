$path = 'd:\Projects\VibeCode\VibeIDEProjects\projects\NotificationService\docs\env.md'
$content = @'
# Реестр переменных окружения

Единый для обеих реализаций (Laravel + Python). Все переменные опциональны —
есть разумные defaults. См. `.env.example` в каждой реализации.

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
| `DATABASE_URL` | `postgres://…/notifications` | Готовая строка подключения (использует Python) |

## Redis

| ENV | Default | Назначение |
|---|---|---|
| `REDIS_HOST` | `redis` | |
| `REDIS_PORT` | `6379` | |
| `REDIS_PASSWORD` | `` | Пусто = без auth |
| `REDIS_DB` | `0` | Номер логической БД |

## Kafka

| ENV | Default | Назначение |
|---|---|---|
| `KAFKA_BROKERS` | `kafka:9092` | CSV brokers |
| `KAFKA_CLIENT_ID` | `notification-service` | Producer / Consumer id |
| `KAFKA_CONSUMER_GROUP` | `notification-service` | Group для consumer-ов |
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

## Расширения (extension points)

| ENV | Default | Назначение |
|---|---|---|
| `NOTIFICATIONS_BROKER` | `kafka` | `kafka` / `rabbitmq` |
| `NOTIFICATIONS_CHANNELS` | `sms,email` | CSV активных каналов |
| `NOTIFICATIONS_SMS_PROVIDERS` | `mock_sms` | CSV провайдеров в порядке fallback |
| `NOTIFICATIONS_EMAIL_PROVIDERS` | `mock_email` | CSV провайдеров в порядке fallback |
| `NOTIFICATIONS_PUSH_PROVIDERS` | `mock_push` | CSV провайдеров в порядке fallback |
| `NOTIFICATIONS_TEMPLATES_ENABLED` | `false` | Резерв (Jinja-шаблоны) |

## Приоритеты и параллелизм

| ENV | Default | Назначение |
|---|---|---|
| `NOTIFICATIONS_DEFAULT_PRIORITY` | `marketing` | Если клиент не указал |
| `NOTIFICATIONS_TOPIC_PREFIX` | `notifications` | Префикс топиков / exchange |
| `NOTIFICATIONS_TRANSACTIONAL_PARALLEL` | `8` | Подсказка для consumer-пула |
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
| `NOTIFICATIONS_IDEMPOTENCY_TTL` | `86400` | TTL резервации/ответа (сек) |
| `NOTIFICATIONS_IDEMPOTENCY_KEY_REQUIRED` | `false` | Требовать заголовок (если `true` — 400 без ключа) |
| `NOTIFICATIONS_DEDUP_WINDOW_SEC` | `300` | Окно дедупликации (5 минут) |

## Rate-limit

| ENV | Default | Назначение |
|---|---|---|
| `NOTIFICATIONS_RATE_LIMIT_ENABLED` | `true` | |
| `NOTIFICATIONS_RATE_LIMIT_RECIPIENT_PER_MIN` | `10` | На одного получателя |
| `NOTIFICATIONS_RATE_LIMIT_PROVIDER_PER_SEC` | `100` | На одного провайдера |

## Observability

| ENV | Default | Назначение |
|---|---|---|
| `NOTIFICATIONS_METRICS_ENABLED` | `true` | |
| `NOTIFICATIONS_METRICS_PORT` | `9090` | Prometheus-порт (если будет выделен) |

## Mock-провайдеры (только dev)

| ENV | Default | Назначение |
|---|---|---|
| `MOCK_SMS_LATENCY_MS` | `50` | Имитация задержки |
| `MOCK_SMS_ERROR_RATE` | `0` | Доля ошибок (0..1) |
| `MOCK_EMAIL_LATENCY_MS` | `80` | |
| `MOCK_EMAIL_ERROR_RATE` | `0` | |
'@
[System.IO.File]::WriteAllText($path, $content, [System.Text.UTF8Encoding]::new($false))
Write-Host ("wrote {0} ({1} bytes)" -f $path, $content.Length)
