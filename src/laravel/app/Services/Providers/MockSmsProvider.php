<?php

declare(strict_types=1);

namespace App\Services\Providers;

use App\Contracts\Provider;
use App\Domain\Notification;
use App\Domain\ProviderException;

/**
 * Mock SMS-провайдер. Задержка и уровень ошибок настраиваются через ENV.
 *
 * Используется в dev/test. В production заменяется на Twilio / SMPP / etc.
 */
final class MockSmsProvider implements Provider
{
    public function __construct(
        private readonly int $latencyMs = 50,
        private readonly float $errorRate = 0.0,
    ) {
    }

    public function name(): string
    {
        return 'mock_sms';
    }

    public function send(Notification $notification): string
    {
        if ($this->latencyMs > 0) {
            usleep($this->latencyMs * 1000);
        }

        if (mt_rand() / mt_getrandmax() < $this->errorRate) {
            throw new ProviderException('mock_sms: simulated failure');
        }

        return 'mock_sms_' . bin2hex(random_bytes(8));
    }
}
