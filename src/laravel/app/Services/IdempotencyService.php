<?php

declare(strict_types=1);

namespace App\Services;

use App\Contracts\IdempotencyStore;
use Illuminate\Support\Facades\Redis;

/**
 * IdempotencyStore поверх Redis.
 *
 * Хранит по два ключа на каждый Idempotency-Key:
 *   {key}:reserved  — ставится на первом хите (NX, TTL = dedup_window)
 *   {key}:response  — JSON оригинального ответа, ставится при первой
 *                     успешной обработке, используется для replay
 */
final class RedisIdempotencyStore implements IdempotencyStore
{
    private const RESERVED_SUFFIX = ':reserved';
    private const RESPONSE_SUFFIX = ':response';

    public function reserve(string $key, string $payloadHash, int $ttl): bool
    {
        $reservationKey = $key . self::RESERVED_SUFFIX;
        $result = Redis::set($reservationKey, $payloadHash, 'EX', $ttl, 'NX');
        return $result === 'OK' || $result === true;
    }

    public function store(string $key, array $response, int $ttl): void
    {
        Redis::set($key . self::RESPONSE_SUFFIX, json_encode($response, JSON_THROW_ON_ERROR), 'EX', $ttl);
    }

    public function fetch(string $key): ?array
    {
        $raw = Redis::get($key . self::RESPONSE_SUFFIX);
        if ($raw === null) {
            return null;
        }
        return json_decode($raw, true, 512, JSON_THROW_ON_ERROR);
    }

    public function release(string $key): void
    {
        Redis::del($key . self::RESERVED_SUFFIX);
    }

    public function payloadHashMatches(string $key, string $payloadHash): bool
    {
        $stored = Redis::get($key . self::RESERVED_SUFFIX);
        return $stored === $payloadHash;
    }
}
