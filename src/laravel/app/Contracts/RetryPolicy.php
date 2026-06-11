<?php

declare(strict_types=1);

namespace App\Contracts;

interface RetryPolicy
{
    public function delayMs(int $attempt): int;

    public function maxAttempts(): int;

    public function shouldGiveUp(int $attempt): bool;
}
