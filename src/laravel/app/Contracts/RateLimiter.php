<?php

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
