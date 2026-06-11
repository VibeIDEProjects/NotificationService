<?php

declare(strict_types=1);

namespace App\Services;

use App\Contracts\RetryPolicy;

/**
 * Экспоненциальный backoff с верхней границей. delay = min(max, base * 2^(attempt-1))
 * Jitter намеренно не добавляется — оставляем детерминированным для тестируемости.
 */
final class ExponentialBackoffRetryPolicy implements RetryPolicy
{
    public function __construct(
        private readonly int $maxAttempts,
        private readonly int $baseDelayMs,
        private readonly int $maxDelayMs,
    ) {
    }

    public function delayMs(int $attempt): int
    {
        $delay = $this->baseDelayMs * (2 ** ($attempt - 1));
        return min($delay, $this->maxDelayMs);
    }

    public function maxAttempts(): int
    {
        return $this->maxAttempts;
    }

    public function shouldGiveUp(int $attempt): bool
    {
        return $attempt > $this->maxAttempts;
    }
}
