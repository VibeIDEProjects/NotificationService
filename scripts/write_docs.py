"""Rewrite openapi.yaml and postman-collection.json in pure ASCII."""

import json
import pathlib

ROOT = pathlib.Path(r"d:\Projects\VibeCode\VibeIDEProjects\projects\NotificationService\docs")

OPENAPI = """openapi: 3.0.3
info:
  title: Notification Service API
  description: |
    Notification microservice. Implementations: Laravel (PHP) and Python (FastAPI).
    Contract is identical for both implementations.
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
    description: Create and inspect notifications
  - name: recipients
    description: Recipient notification history
  - name: health
    description: Health checks

paths:
  /health/live:
    get:
      tags: [health]
      summary: Liveness probe
      description: Returns 200 if the process is alive. Does not check dependencies.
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
      description: Checks Postgres, Redis, broker connectivity.
      responses:
        "200":
          description: All dependencies are reachable
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/HealthResponse"
        "503":
          description: At least one dependency is unreachable
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/HealthResponse"

  /api/v1/notifications:
    post:
      tags: [notifications]
      summary: Create notification(s)
      description: |
        Creates a batch of notifications (one per recipient). Write is
        transactional and idempotent (when Idempotency-Key is supplied).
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
          description: Notifications accepted to the queue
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
      summary: Get a notification by ID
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
      summary: Notification history for a recipient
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
      description: UUID. A repeat request with the same key returns the cached response.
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
      description: Trace identifier (end-to-end)
      schema:
        type: string
        format: uuid

  responses:
    BadRequest:
      description: Validation error
      content:
        application/json:
          schema:
            $ref: "#/components/schemas/Error"
    Unauthorized:
      description: Unauthorized
      content:
        application/json:
          schema:
            $ref: "#/components/schemas/Error"
    NotFound:
      description: Not found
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
          description: Must be in NOTIFICATIONS_CHANNELS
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
            text: "Your code: 1234"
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
"""

POSTMAN = {
    "info": {
        "name": "Notification Service",
        "description": "Postman collection for the Notification Service API.",
        "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
    },
    "item": [
        {
            "name": "Health live",
            "request": {
                "method": "GET",
                "header": [],
                "url": {
                    "raw": "{{baseUrl}}/health/live",
                    "host": ["{{baseUrl}}"],
                    "path": ["health", "live"],
                },
            },
        },
        {
            "name": "Health ready",
            "request": {
                "method": "GET",
                "header": [],
                "url": {
                    "raw": "{{baseUrl}}/health/ready",
                    "host": ["{{baseUrl}}"],
                    "path": ["health", "ready"],
                },
            },
        },
        {
            "name": "Create notifications (SMS transactional)",
            "request": {
                "method": "POST",
                "header": [
                    {"key": "Content-Type", "value": "application/json"},
                    {"key": "Idempotency-Key", "value": "11111111-2222-3333-4444-555555555555"},
                ],
                "body": {
                    "mode": "raw",
                    "raw": json.dumps(
                        {
                            "channel": "sms",
                            "priority": "transactional",
                            "recipients": ["00000000-0000-0000-0000-000000000001"],
                            "payload": {"text": "Hello!"},
                        }
                    ),
                },
                "url": {
                    "raw": "{{baseUrl}}/api/v1/notifications",
                    "host": ["{{baseUrl}}"],
                    "path": ["api", "v1", "notifications"],
                },
            },
        },
        {
            "name": "Get notification by ID",
            "request": {
                "method": "GET",
                "header": [],
                "url": {
                    "raw": "{{baseUrl}}/api/v1/notifications/00000000-0000-0000-0000-000000000001",
                    "host": ["{{baseUrl}}"],
                    "path": ["api", "v1", "notifications", "00000000-0000-0000-0000-000000000001"],
                },
            },
        },
        {
            "name": "Recipient history",
            "request": {
                "method": "GET",
                "header": [],
                "url": {
                    "raw": "{{baseUrl}}/api/v1/recipients/00000000-0000-0000-0000-000000000001/notifications?limit=50&offset=0",
                    "host": ["{{baseUrl}}"],
                    "path": ["api", "v1", "recipients", "00000000-0000-0000-0000-000000000001", "notifications"],
                    "query": [
                        {"key": "limit", "value": "50"},
                        {"key": "offset", "value": "0"},
                    ],
                },
            },
        },
    ],
    "variable": [
        {"key": "baseUrl", "value": "http://localhost:8080", "type": "string"},
    ],
}


def main() -> None:
    (ROOT / "openapi.yaml").write_text(OPENAPI, encoding="ascii")
    (ROOT / "postman-collection.json").write_text(
        json.dumps(POSTMAN, indent=2, ensure_ascii=True), encoding="ascii"
    )
    print(f"openapi.yaml: {(ROOT / 'openapi.yaml').stat().st_size} bytes")
    print(f"postman-collection.json: {(ROOT / 'postman-collection.json').stat().st_size} bytes")


if __name__ == "__main__":
    main()
