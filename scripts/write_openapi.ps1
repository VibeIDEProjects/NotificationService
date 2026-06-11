$path = 'd:\Projects\VibeCode\VibeIDEProjects\projects\NotificationService\docs\openapi.yaml'
$content = @'
openapi: 3.0.3
info:
  title: Notification Service API
  description: |
    Микросервис уведомлений. Реализации: Laravel (PHP), Python (FastAPI).
    Контракт идентичен для обеих реализаций.
  version: 0.1.0
  contact:
    name: Notification Service team
  license:
    name: MIT
servers:
  - url: http://localhost:8080
    description: Local docker-compose
  - url: https://notifications.internal.example.com
    description: Production

tags:
  - name: notifications
    description: Создание и просмотр уведомлений
  - name: recipients
    description: История уведомлений получателя
  - name: health
    description: Health-checks

paths:
  /health/live:
    get:
      tags: [health]
      summary: Liveness probe
      description: Возвращает 200, если процесс жив. Не проверяет зависимости.
      responses:
        "200":
          description: OK
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/HealthResponse"

  /health/ready:
    get:
      tags: [health]
      summary: Readiness probe
      description: Проверяет подключение к Postgres, Redis, брокеру.
      responses:
        "200":
          description: Все зависимости доступны
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/HealthResponse"
        "503":
          description: Хотя бы одна зависимость недоступна
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/HealthResponse"

  /api/v1/notifications:
    post:
      tags: [notifications]
      summary: Создать уведомление(я)
      description: |
        Создаёт батч уведомлений (по одному на каждого получателя). Запись
        транзакционная, идемпотентная (при наличии `Idempotency-Key`).
      parameters:
        - $ref: "#/components/parameters/IdempotencyKey"
        - $ref: "#/components/parameters/TraceId"
      requestBody:
        required: true
        content:
          application/json:
            schema:
              $ref: "#/components/schemas/CreateNotificationRequest"
      responses:
        "202":
          description: Уведомления приняты в очередь
          headers:
            X-Trace-Id:
              $ref: "#/components/headers/TraceId"
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/CreateNotificationResponse"
        "400":
          $ref: "#/components/responses/BadRequest"
        "401":
          $ref: "#/components/responses/Unauthorized"

  /api/v1/notifications/{id}:
    get:
      tags: [notifications]
      summary: Получить уведомление по ID
      parameters:
        - name: id
          in: path
          required: true
          schema:
            type: string
            format: uuid
      responses:
        "200":
          description: OK
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/Notification"
        "404":
          $ref: "#/components/responses/NotFound"

  /api/v1/recipients/{id}/notifications:
    get:
      tags: [recipients]
      summary: История уведомлений получателя
      parameters:
        - name: id
          in: path
          required: true
          schema:
            type: string
            format: uuid
        - name: status
          in: query
          schema:
            type: string
            enum: [queued, sent, delivered, failed]
        - name: channel
          in: query
          schema:
            type: string
            enum: [sms, email, push]
        - name: priority
          in: query
          schema:
            type: string
            enum: [transactional, critical, marketing]
        - name: limit
          in: query
          schema:
            type: integer
            minimum: 1
            maximum: 200
            default: 50
        - name: offset
          in: query
          schema:
            type: integer
            minimum: 0
            default: 0
      responses:
        "200":
          description: OK
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/RecipientHistory"
        "404":
          $ref: "#/components/responses/NotFound"

components:
  parameters:
    IdempotencyKey:
      name: Idempotency-Key
      in: header
      required: false
      description: UUID. Повторный запрос с тем же ключом вернёт закэшированный ответ.
      schema:
        type: string
        format: uuid
    TraceId:
      name: X-Trace-Id
      in: header
      required: false
      schema:
        type: string
        format: uuid

  headers:
    TraceId:
      description: Идентификатор трассировки (сквозной)
      schema:
        type: string
        format: uuid

  responses:
    BadRequest:
      description: Ошибка валидации
      content:
        application/json:
          schema:
            $ref: "#/components/schemas/Error"
    Unauthorized:
      description: Не авторизован
      content:
        application/json:
          schema:
            $ref: "#/components/schemas/Error"
    NotFound:
      description: Не найдено
      content:
        application/json:
          schema:
            $ref: "#/components/schemas/Error"

  schemas:
    HealthResponse:
      type: object
      required: [status]
      properties:
        status:
          type: string
          enum: [ok, down]
        checks:
          type: object
          additionalProperties: true

    CreateNotificationRequest:
      type: object
      required: [channel, priority, recipients, payload]
      properties:
        channel:
          type: string
          enum: [sms, email, push]
          description: Должен быть в `NOTIFICATIONS_CHANNELS`
        priority:
          type: string
          enum: [transactional, critical, marketing]
        recipients:
          type: array
          minItems: 1
          maxItems: 10000
          items:
            type: string
            format: uuid
        payload:
          type: object
          additionalProperties: true
          example:
            text: "Ваш код: 1234"
        scheduled_at:
          type: string
          format: date-time
          nullable: true

    CreateNotificationResponse:
      type: object
      required: [notification_ids, status, trace_id, idempotent_replay]
      properties:
        notification_ids:
          type: array
          items:
            type: string
            format: uuid
        status:
          type: string
          enum: [queued]
        trace_id:
          type: string
          format: uuid
        idempotent_replay:
          type: boolean

    Notification:
      type: object
      properties:
        id:
          type: string
          format: uuid
        recipient_id:
          type: string
          format: uuid
          nullable: true
        channel:
          type: string
          enum: [sms, email, push]
        priority:
          type: string
          enum: [transactional, critical, marketing]
        payload:
          type: object
          additionalProperties: true
        idempotency_key:
          type: string
          format: uuid
          nullable: true
        status:
          type: string
          enum: [queued, sent, delivered, failed]
        provider:
          type: string
          nullable: true
        attempts:
          type: integer
        last_error:
          type: string
          nullable: true
        provider_message_id:
          type: string
          nullable: true
        scheduled_at:
          type: string
          format: date-time
          nullable: true
        sent_at:
          type: string
          format: date-time
          nullable: true
        delivered_at:
          type: string
          format: date-time
          nullable: true
        created_at:
          type: string
          format: date-time
          nullable: true
        updated_at:
          type: string
          format: date-time
          nullable: true

    RecipientHistory:
      type: object
      required: [recipient_id, total, limit, offset, items]
      properties:
        recipient_id:
          type: string
          format: uuid
        total:
          type: integer
        limit:
          type: integer
        offset:
          type: integer
        items:
          type: array
          items:
            $ref: "#/components/schemas/Notification"

    Error:
      type: object
      required: [error, message]
      properties:
        error:
          type: string
          example: validation_failed
        message:
          type: string
        trace_id:
          type: string
          format: uuid
'@
[System.IO.File]::WriteAllText($path, $content, [System.Text.UTF8Encoding]::new($false))
Write-Host ("wrote {0} ({1} bytes)" -f $path, $content.Length)
