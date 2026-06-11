"""Перевод комментариев в PHP: app/Domain/ + app/Contracts/."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "laravel" / "app"


def write(rel: str, content: str) -> None:
    p = SRC / rel
    p.write_text(content, encoding="utf-8")
    print(f"OK: {p.relative_to(ROOT)} ({p.stat().st_size} B)")


# --- Domain/Notification.php ---
write("Domain/Notification.php", r"""<?php

declare(strict_types=1);

namespace App\Domain;

/**
 * Доменная сущность — Notification.
 *
 * Зеркалит таблицу `notifications`: одна строка существует для каждой
 * попытки отправки. Та же строка обновляется по мере прохождения статуса
 * по жизненному циклу.
 */
final class Notification
{
    public function __construct(
        public readonly string $id,
        public readonly string $recipientId,
        public readonly string $channel,
        public readonly Priority $priority,
        public readonly array $payload,
        public readonly ?string $idempotencyKey,
        public Status $status = Status::Queued,
        public ?string $provider = null,
        public int $attempts = 0,
        public ?string $lastError = null,
        public ?string $providerMessageId = null,
        public ?\DateTimeImmutable $scheduledAt = null,
        public ?\DateTimeImmutable $sentAt = null,
        public ?\DateTimeImmutable $deliveredAt = null,
        public ?\DateTimeImmutable $createdAt = null,
        public ?\DateTimeImmutable $updatedAt = null,
    ) {
    }

    public function toArray(): array
    {
        return [
            'id' => $this->id,
            'recipient_id' => $this->recipientId,
            'channel' => $this->channel,
            'priority' => $this->priority->value,
            'payload' => $this->payload,
            'idempotency_key' => $this->idempotencyKey,
            'status' => $this->status->value,
            'provider' => $this->provider,
            'attempts' => $this->attempts,
            'last_error' => $this->lastError,
            'provider_message_id' => $this->providerMessageId,
            'scheduled_at' => $this->scheduledAt?->format(\DateTimeInterface::ATOM),
            'sent_at' => $this->sentAt?->format(\DateTimeInterface::ATOM),
            'delivered_at' => $this->deliveredAt?->format(\DateTimeInterface::ATOM),
            'created_at' => $this->createdAt?->format(\DateTimeInterface::ATOM),
            'updated_at' => $this->updatedAt?->format(\DateTimeInterface::ATOM),
        ];
    }
}
""")


# --- Domain/Priority.php ---
write("Domain/Priority.php", r"""<?php

declare(strict_types=1);

namespace App\Domain;

/**
 * Приоритет определяет routing key/топик и размер пула консьюмеров.
 *
 * Больший вес = выше приоритет. Транзакционные уведомления обходят
 * очереди и отправляются первыми.
 */
enum Priority: string
{
    case Transactional = 'transactional';
    case Critical = 'critical';
    case Marketing = 'marketing';

    public function weight(): int
    {
        return match ($this) {
            self::Transactional => 100,
            self::Critical => 50,
            self::Marketing => 10,
        };
    }

    public function topicKey(): string
    {
        return $this->value;
    }
}
""")


# --- Domain/ProviderException.php ---
write("Domain/ProviderException.php", r"""<?php

declare(strict_types=1);

namespace App\Domain;

class ProviderException extends \RuntimeException
{
}
""")


# --- Domain/Status.php ---
write("Domain/Status.php", r"""<?php

declare(strict_types=1);

namespace App\Domain;

/**
 * Жизненный цикл уведомления.
 *
 *   QUEUED ──▶ SENT ──▶ DELIVERED   (терминальный успех)
 *      │         │
 *      │         └────▶ FAILED       (терминальная ошибка)
 *      └────────────────▶ FAILED
 */
enum Status: string
{
    case Queued = 'queued';
    case Sent = 'sent';
    case Delivered = 'delivered';
    case Failed = 'failed';

    public function isTerminal(): bool
    {
        return match ($this) {
            self::Delivered, self::Failed => true,
            self::Queued, self::Sent => false,
        };
    }

    public function canTransitionTo(self $next): bool
    {
        return match ([$this, $next]) {
            [self::Queued, self::Sent],
            [self::Queued, self::Failed],
            [self::Sent, self::Delivered],
            [self::Sent, self::Failed] => true,
            default => false,
        };
    }
}
""")


# --- Contracts/Channel.php ---
write("Contracts/Channel.php", r"""<?php

declare(strict_types=1);

namespace App\Contracts;

use App\Domain\Notification;

/**
 * Результат попытки отправки канала.
 */
final readonly class DispatchResult
{
    public function __construct(
        public bool $success,
        public ?string $providerName = null,
        public ?string $providerMessageId = null,
        public ?string $error = null,
    ) {
    }

    public static function ok(string $providerName, ?string $providerMessageId = null): self
    {
        return new self(true, $providerName, $providerMessageId);
    }

    public static function fail(string $error): self
    {
        return new self(false, null, null, $error);
    }
}

/**
 * Подключаемый канал доставки. Резолвит цепочку провайдеров и отправляет уведомление.
 *
 * Реализации: App\Services\Channels\SmsChannel, EmailChannel, ...
 */
interface Channel
{
    public function name(): string;

    public function send(Notification $notification): DispatchResult;
}
""")


# --- Contracts/IdempotencyStore.php ---
write("Contracts/IdempotencyStore.php", r"""<?php

declare(strict_types=1);

namespace App\Contracts;

interface IdempotencyStore
{
    public function reserve(string $key, string $payloadHash, int $ttl): bool;

    public function store(string $key, array $response, int $ttl): void;

    public function fetch(string $key): ?array;

    public function release(string $key): void;
}
""")


# --- Contracts/MessageBroker.php ---
write("Contracts/MessageBroker.php", r"""<?php

declare(strict_types=1);

namespace App\Contracts;

use Closure;

/**
 * Подключаемый контракт брокера сообщений.
 *
 * Реализации: App\Services\Brokers\KafkaBroker, RabbitMqBroker.
 * Выбирается через NOTIFICATIONS_BROKER (config/notifications.php).
 */
interface MessageBroker
{
    /**
     * Публикует сообщение в указанный топик (Kafka) или exchange+routing-key (RabbitMQ).
     *
     * @param  string  $topic  топик или routing key (например, "transactional", "marketing", "dlq")
     * @param  array<string,mixed>  $payload  сериализованное тело сообщения
     * @param  array<string,string>  $headers  trace_id, idempotency_key и т.д.
     */
    public function publish(string $topic, array $payload, array $headers = []): void;

    /**
     * Запускает потребление сообщений. Handler вызывается для каждого сообщения.
     * Он обязан вызвать $broker->ack() или $broker->nack() через второй аргумент.
     *
     * @param  list<string>  $topics
     */
    public function consume(array $topics, Closure $handler): void;

    public function ack(string $topic, string $messageId): void;

    public function nack(string $topic, string $messageId, bool $requeue = false): void;
}
""")


# --- Contracts/PriorityResolver.php ---
write("Contracts/PriorityResolver.php", r"""<?php

declare(strict_types=1);

namespace App\Contracts;

use App\Domain\Priority;

/**
 * Сопоставляет Priority конкретному топику / routing key брокера.
 */
interface PriorityResolver
{
    public function topicFor(Priority $priority): string;

    public function routingKeyFor(Priority $priority): string;
}
""")


# --- Contracts/Provider.php ---
write("Contracts/Provider.php", r"""<?php

declare(strict_types=1);

namespace App\Contracts;

use App\Domain\Notification;

/**
 * Подключаемый транспортный провайдер (Twilio, Sendgrid, SMPP, mock, ...).
 *
 * Провайдеры — это stateless-обёртки над реальным шлюзом. Они ОБЯЗАНЫ
 * бросать ProviderException на временных ошибках, чтобы канал мог попробовать
 * следующего провайдера в цепочке.
 */
interface Provider
{
    public function name(): string;

    /**
     * @throws ProviderException на временной или постоянной ошибке.
     */
    public function send(Notification $notification): string; // возвращает provider_message_id
}
""")


# --- Contracts/RateLimiter.php ---
write("Contracts/RateLimiter.php", r"""<?php

declare(strict_types=1);

namespace App\Contracts;

interface RateLimiter
{
    /**
     * Пытается потратить один токен из бакета.
     * Возвращает true, если разрешено; false, если сработал rate-limit.
     */
    public function tryAcquire(string $bucket, int $maxTokens, int $windowSeconds): bool;
}
""")


# --- Contracts/RetryPolicy.php ---
write("Contracts/RetryPolicy.php", r"""<?php

declare(strict_types=1);

namespace App\Contracts;

interface RetryPolicy
{
    public function delayMs(int $attempt): int;

    public function maxAttempts(): int;

    public function shouldGiveUp(int $attempt): bool;
}
""")
