<?php

declare(strict_types=1);

namespace App\Services;

use App\Contracts\RateLimiter;
use Illuminate\Support\Facades\Redis;

/**
 * Простой fixed-window rate limiter поверх Redis INCR + EXPIRE.
 * Для более плавной кривой замените на token-bucket (Lua-скрипт).
 */
final class RedisRateLimiter implements RateLimiter
{
    public function tryAcquire(string $bucket, int $maxTokens, int $windowSeconds): bool
    {
        $key = "ratelimit:{$bucket}:" . floor(time() / $windowSeconds);
        $count = (int) Redis::incr($key);
        if ($count === 1) {
            Redis::expire($key, $windowSeconds);
        }
        return $count <= $maxTokens;
    }
}
