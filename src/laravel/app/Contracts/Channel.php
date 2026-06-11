<?php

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
