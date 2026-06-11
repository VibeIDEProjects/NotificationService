<?php

declare(strict_types=1);

namespace App\Services\Providers;

use App\Contracts\Provider;
use App\Domain\Notification;
use App\Domain\ProviderException;

/**
 * Mock email-провайдер. Задержка и уровень ошибок настраиваются через ENV.
 *
 * Используется в dev/test. В production заменяется на Sendgrid / SES / etc.
 */
final class MockEmailProvider implements Provider
{
    public function __construct(
        private readonly int $latencyMs = 80,
        private readonly float $errorRate = 0.0,
    ) {
    }

    public function name(): string
    {
        return 'mock_email';
    }

    public function send(Notification $notification): string
    {
        if ($this->latencyMs > 0) {
            usleep($this->latencyMs * 1000);
        }

        if (mt_rand() / mt_getrandmax() < $this->errorRate) {
            throw new ProviderException('mock_email: simulated failure');
        }

        return 'mock_email_' . bin2hex(random_bytes(8));
    }
}
