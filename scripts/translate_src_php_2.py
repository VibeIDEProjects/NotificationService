"""Перевод комментариев в PHP: app/Services/ (core-сервисы)."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "laravel" / "app"


def write(rel: str, content: str) -> None:
    p = SRC / rel
    p.write_text(content, encoding="utf-8")
    print(f"OK: {p.relative_to(ROOT)} ({p.stat().st_size} B)")


# --- Services/DefaultPriorityResolver.php ---
write("Services/DefaultPriorityResolver.php", r"""<?php

declare(strict_types=1);

namespace App\Services;

use App\Contracts\PriorityResolver;
use App\Domain\Priority;

final class DefaultPriorityResolver implements PriorityResolver
{
    public function topicFor(Priority $priority): string
    {
        $prefix = (string) config('notifications.topic_prefix', 'notifications');
        return "{$prefix}.{$priority->value}";
    }

    public function routingKeyFor(Priority $priority): string
    {
        return $priority->value;
    }
}
""")


# --- Services/ExponentialBackoffRetryPolicy.php ---
write("Services/ExponentialBackoffRetryPolicy.php", r"""<?php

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
""")


# --- Services/IdempotencyService.php ---
write("Services/IdempotencyService.php", r"""<?php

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
""")


# --- Services/NotificationService.php ---
write("Services/NotificationService.php", r"""<?php

declare(strict_types=1);

namespace App\Services;

use App\Contracts\IdempotencyStore;
use App\Contracts\MessageBroker;
use App\Contracts\PriorityResolver;
use App\Domain\Notification;
use App\Domain\Priority;
use App\Domain\Status;
use App\Services\Brokers\BrokerFactory;
use Illuminate\Support\Facades\DB;
use Ramsey\Uuid\Uuid;

/**
 * Верхнеуровневый оркестратор. Публичные точки входа:
 *   - create(): валидирует, персистит, возвращает id
 *   - dispatch(): тик outbox-публишера (вызывается worker'ом)
 *
 * Этот сервис broker-agnostic. Он пишет в БД + outbox в одной транзакции;
 * брокера касается только outbox-публишер.
 */
final class NotificationService
{
    public function __construct(
        private readonly BrokerFactory $brokerFactory,
        private readonly PriorityResolver $priorityResolver,
        private readonly IdempotencyStore $idempotency,
    ) {
    }

    /**
     * Создаёт пакет уведомлений.
     *
     * @param  list<string>  $recipientIds
     * @return array{notification_ids: list<string>, idempotent_replay: bool}
     */
    public function create(
        string $channel,
        Priority $priority,
        array $recipientIds,
        array $payload,
        ?string $idempotencyKey = null,
        ?\DateTimeImmutable $scheduledAt = null,
    ): array {
        $payloadHash = $this->hashPayload($channel, $recipientIds, $payload);

        if ($idempotencyKey !== null) {
            $existing = $this->idempotency->fetch($idempotencyKey);
            if ($existing !== null) {
                return [
                    'notification_ids' => $existing['notification_ids'],
                    'idempotent_replay' => true,
                ];
            }
            $reserved = $this->idempotency->reserve(
                $idempotencyKey,
                $payloadHash,
                (int) config('notifications.idempotency.ttl', 86400),
            );
            if (!$reserved) {
                usleep(50_000);
                $existing = $this->idempotency->fetch($idempotencyKey);
                if ($existing !== null) {
                    return [
                        'notification_ids' => $existing['notification_ids'],
                        'idempotent_replay' => true,
                    ];
                }
            }
        }

        $notifications = [];
        $outboxRows = [];

        DB::transaction(function () use (
            $channel, $priority, $recipientIds, $payload, $idempotencyKey,
            $scheduledAt, &$notifications, &$outboxRows
        ) {
            foreach ($recipientIds as $recipientId) {
                $id = Uuid::uuid4()->toString();
                $now = new \DateTimeImmutable();

                DB::table('notifications')->insert([
                    'id' => $id,
                    'recipient_id' => $recipientId,
                    'channel' => $channel,
                    'priority' => $priority->value,
                    'payload' => json_encode($payload, JSON_THROW_ON_ERROR),
                    'idempotency_key' => $idempotencyKey,
                    'status' => Status::Queued->value,
                    'attempts' => 0,
                    'scheduled_at' => $scheduledAt?->format('Y-m-d H:i:s'),
                    'created_at' => $now->format('Y-m-d H:i:s'),
                    'updated_at' => $now->format('Y-m-d H:i:s'),
                ]);

                $notifications[] = $id;

                $outboxRows[] = [
                    'aggregate_id' => $id,
                    'event_type' => 'notification.created',
                    'payload' => json_encode([
                        'notification_id' => $id,
                        'recipient_id' => $recipientId,
                        'channel' => $channel,
                        'priority' => $priority->value,
                        'payload' => $payload,
                    ], JSON_THROW_ON_ERROR),
                    'attempts' => 0,
                    'created_at' => $now->format('Y-m-d H:i:s'),
                ];
            }

            DB::table('outbox')->insert($outboxRows);
        });

        $response = ['notification_ids' => $notifications];
        if ($idempotencyKey !== null) {
            $this->idempotency->store($idempotencyKey, $response, (int) config('notifications.idempotency.ttl', 86400));
        }

        return ['notification_ids' => $notifications, 'idempotent_replay' => false];
    }

    /**
     * Тик outbox-публишера. Читает неопубликованные строки, шлёт в брокер, помечает.
     */
    public function dispatch(int $batchSize = 100): int
    {
        $broker = $this->brokerFactory->make();
        $rows = DB::table('outbox')
            ->whereNull('published_at')
            ->orderBy('created_at')
            ->limit($batchSize)
            ->get();

        $published = 0;
        foreach ($rows as $row) {
            $payload = json_decode($row->payload, true, 512, JSON_THROW_ON_ERROR);
            $topic = $this->priorityResolver->routingKeyFor(Priority::from($payload['priority']));
            try {
                $broker->publish($topic, $payload, [
                    'message_id' => $row->aggregate_id,
                    'aggregate_id' => $row->aggregate_id,
                ]);
                DB::table('outbox')
                    ->where('id', $row->id)
                    ->update(['published_at' => now(), 'attempts' => $row->attempts + 1]);
                $published++;
            } catch (\Throwable $e) {
                DB::table('outbox')
                    ->where('id', $row->id)
                    ->update(['attempts' => $row->attempts + 1]);
            }
        }
        return $published;
    }

    private function hashPayload(string $channel, array $recipientIds, array $payload): string
    {
        sort($recipientIds);
        return hash('sha256', $channel . '|' . implode(',', $recipientIds) . '|' . json_encode($payload, JSON_THROW_ON_ERROR));
    }
}
""")


# --- Services/RedisRateLimiter.php ---
write("Services/RedisRateLimiter.php", r"""<?php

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
""")
