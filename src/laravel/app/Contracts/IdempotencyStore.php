<?php

declare(strict_types=1);

namespace App\Contracts;

interface IdempotencyStore
{
    public function reserve(string $key, string $payloadHash, int $ttl): bool;

    public function store(string $key, array $response, int $ttl): void;

    public function fetch(string $key): ?array;

    public function release(string $key): void;
}
