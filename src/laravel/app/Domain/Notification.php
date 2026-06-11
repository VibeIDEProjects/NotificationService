<?php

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
