<?php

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
