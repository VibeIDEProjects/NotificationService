"""Перевод комментариев в PHP: providers/ + workers/ + health/notif/recipient controllers."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "laravel" / "app"


def write(rel: str, content: str) -> None:
    p = SRC / rel
    p.write_text(content, encoding="utf-8")
    print(f"OK: {p.relative_to(ROOT)} ({p.stat().st_size} B)")


# --- Services/Providers/MockEmailProvider.php ---
write("Services/Providers/MockEmailProvider.php", r"""<?php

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
""")


# --- Services/Providers/MockSmsProvider.php ---
write("Services/Providers/MockSmsProvider.php", r"""<?php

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
""")


# --- Workers/NotificationConsumer.php ---
write("Workers/NotificationConsumer.php", r"""<?php

declare(strict_types=1);

namespace App\Workers;

use App\Contracts\MessageBroker;
use App\Contracts\RetryPolicy;
use App\Domain\Priority;
use App\Domain\Status;
use App\Services\Brokers\BrokerFactory;
use App\Services\Channels\ChannelRegistry;
use Illuminate\Support\Facades\DB;
use PhpAmqpLib\Message\AMQPMessage;
use Psr\Log\LoggerInterface;

/**
 * Долгоживущий consumer. Читает из брокера, отправляет через ChannelRegistry,
 * обновляет статус уведомления, обрабатывает retry/DLQ.
 *
 * Запускается: `php artisan notifications:consume`
 */
final class NotificationConsumer
{
    public function __construct(
        private readonly BrokerFactory $brokerFactory,
        private readonly ChannelRegistry $channels,
        private readonly RetryPolicy $retryPolicy,
        private readonly ?LoggerInterface $logger = null,
    ) {
    }

    public function run(?string $priorityFilter = null): void
    {
        $broker = $this->brokerFactory->make();
        $topics = $priorityFilter !== null
            ? [$priorityFilter]
            : ['transactional', 'critical', 'marketing'];

        $broker->consume($topics, function (array $envelope, MessageBroker $broker, string $topic) {
            $this->handle($envelope, $broker, $topic);
        });
    }

    public function handle(array $envelope, MessageBroker $broker, string $topic): void
    {
        $payload = $envelope['payload'];
        $messageId = $envelope['message_id'];
        $headers = $envelope['headers'];

        $notificationId = $payload['notification_id'] ?? $messageId;

        $row = DB::table('notifications')
            ->where('id', $notificationId)
            ->lockForUpdate()
            ->first();

        if ($row === null) {
            $this->ack($envelope, $broker);
            return;
        }
        if ($row->status === Status::Delivered->value || $row->status === Status::Failed->value) {
            $this->ack($envelope, $broker);
            return;
        }

        $attempts = (int) $row->attempts + 1;

        $channel = $this->channels->get($row->channel);
        $notification = new \App\Domain\Notification(
            id: $row->id,
            recipientId: $row->recipient_id,
            channel: $row->channel,
            priority: Priority::from($row->priority),
            payload: json_decode($row->payload, true, 512, JSON_THROW_ON_ERROR),
            idempotencyKey: $row->idempotency_key,
            status: Status::from($row->status),
            attempts: $attempts,
        );

        $result = $channel->send($notification);

        if ($result->success) {
            DB::table('notifications')->where('id', $notificationId)->update([
                'status' => Status::Sent->value,
                'provider' => $result->providerName,
                'provider_message_id' => $result->providerMessageId,
                'sent_at' => now(),
                'attempts' => $attempts,
                'updated_at' => now(),
            ]);
            $this->logStatusTransition($notificationId, $row->status, Status::Sent->value, $result->providerName);
            $this->ack($envelope, $broker);
        } else {
            if ($this->retryPolicy->shouldGiveUp($attempts)) {
                DB::table('notifications')->where('id', $notificationId)->update([
                    'status' => Status::Failed->value,
                    'last_error' => $result->error,
                    'attempts' => $attempts,
                    'updated_at' => now(),
                ]);
                $broker->publish('dlq', $payload, ['message_id' => $messageId, 'final_error' => (string) $result->error]);
                $this->logStatusTransition($notificationId, $row->status, Status::Failed->value, null, $result->error);
                $this->ack($envelope, $broker);
            } else {
                DB::table('notifications')->where('id', $notificationId)->update([
                    'attempts' => $attempts,
                    'last_error' => $result->error,
                    'updated_at' => now(),
                ]);
                usleep((int) ($this->retryPolicy->delayMs($attempts) * 1000));
                $this->nack($envelope, $broker, requeue: true);
            }
        }
    }

    private function ack(array $envelope, MessageBroker $broker): void
    {
        $broker->ack($envelope['topic'], $envelope['message_id']);
        if (isset($envelope['_amqp_message']) && $envelope['_amqp_message'] instanceof AMQPMessage) {
            $envelope['_amqp_message']->ack();
        }
    }

    private function nack(array $envelope, MessageBroker $broker, bool $requeue): void
    {
        $broker->nack($envelope['topic'], $envelope['message_id'], $requeue);
        if (isset($envelope['_amqp_message']) && $envelope['_amqp_message'] instanceof AMQPMessage) {
            $envelope['_amqp_message']->nack($requeue);
        }
    }

    private function logStatusTransition(string $notificationId, ?string $from, string $to, ?string $provider = null, ?string $error = null): void
    {
        DB::table('notification_status_history')->insert([
            'notification_id' => $notificationId,
            'from_status' => $from,
            'to_status' => $to,
            'meta' => json_encode(array_filter(['provider' => $provider, 'error' => $error]), JSON_THROW_ON_ERROR),
            'created_at' => now(),
        ]);
        $this->logger?->info('notification.status_changed', [
            'notification_id' => $notificationId,
            'from' => $from,
            'to' => $to,
            'provider' => $provider,
            'error' => $error,
        ]);
    }
}
""")


# --- Http/Controllers/HealthController.php ---
write("Http/Controllers/HealthController.php", r"""<?php

declare(strict_types=1);

namespace App\Http\Controllers;

use Illuminate\Http\JsonResponse;
use Illuminate\Routing\Controller;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Redis;

final class HealthController extends Controller
{
    public function live(): JsonResponse
    {
        return response()->json(['status' => 'ok', 'checks' => []]);
    }

    public function ready(): JsonResponse
    {
        $checks = [];

        $start = microtime(true);
        try {
            DB::select('SELECT 1');
            $checks['postgres'] = ['ok' => true, 'latency_ms' => $this->elapsed($start)];
        } catch (\Throwable $e) {
            $checks['postgres'] = ['ok' => false, 'error' => $e->getMessage()];
        }

        $start = microtime(true);
        try {
            Redis::ping();
            $checks['redis'] = ['ok' => true, 'latency_ms' => $this->elapsed($start)];
        } catch (\Throwable $e) {
            $checks['redis'] = ['ok' => false, 'error' => $e->getMessage()];
        }

        $allOk = array_reduce($checks, fn ($carry, $c) => $carry && $c['ok'], true);

        return response()->json([
            'status' => $allOk ? 'ok' : 'down',
            'checks' => $checks,
        ], $allOk ? 200 : 503);
    }

    private function elapsed(float $start): float
    {
        return round((microtime(true) - $start) * 1000, 2);
    }
}
""")


# --- Http/Controllers/Api/V1/NotificationController.php ---
write("Http/Controllers/Api/V1/NotificationController.php", r"""<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api\V1;

use App\Domain\Priority;
use App\Domain\Status;
use App\Services\NotificationService;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Routing\Controller;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\Rule;
use Ramsey\Uuid\Uuid;

final class NotificationController extends Controller
{
    public function __construct(private readonly NotificationService $service)
    {
    }

    public function store(Request $request): JsonResponse
    {
        $data = $request->validate([
            'channel' => ['required', 'string', Rule::in(config('notifications.channels'))],
            'priority' => ['required', 'string', Rule::in(['transactional', 'critical', 'marketing'])],
            'recipients' => ['required', 'array', 'min:1', 'max:10000'],
            'recipients.*' => ['required', 'uuid'],
            'payload' => ['required', 'array'],
            'scheduled_at' => ['nullable', 'date'],
        ]);

        $scheduledAt = isset($data['scheduled_at']) ? new \DateTimeImmutable($data['scheduled_at']) : null;

        $result = $this->service->create(
            channel: $data['channel'],
            priority: Priority::from($data['priority']),
            recipientIds: $data['recipients'],
            payload: $data['payload'],
            idempotencyKey: $request->attributes->get('idempotency_key'),
            scheduledAt: $scheduledAt,
        );

        return response()->json([
            'notification_ids' => $result['notification_ids'],
            'status' => Status::Queued->value,
            'trace_id' => $request->attributes->get('trace_id'),
            'idempotent_replay' => $result['idempotent_replay'],
        ], 202);
    }

    public function show(string $id): JsonResponse
    {
        if (!Uuid::isValid($id)) {
            return response()->json(['error' => 'invalid_id', 'message' => 'Invalid UUID'], 400);
        }

        $row = DB::table('notifications')->where('id', $id)->first();
        if ($row === null) {
            return response()->json(['error' => 'not_found', 'message' => 'Notification not found'], 404);
        }

        return response()->json($this->rowToDto($row));
    }

    private function rowToDto(object $row): array
    {
        return [
            'id' => $row->id,
            'recipient_id' => $row->recipient_id,
            'channel' => $row->channel,
            'priority' => $row->priority,
            'payload' => json_decode($row->payload, true),
            'idempotency_key' => $row->idempotency_key,
            'status' => $row->status,
            'provider' => $row->provider,
            'attempts' => (int) $row->attempts,
            'last_error' => $row->last_error,
            'provider_message_id' => $row->provider_message_id,
            'scheduled_at' => $row->scheduled_at,
            'sent_at' => $row->sent_at,
            'delivered_at' => $row->delivered_at,
            'created_at' => $row->created_at,
            'updated_at' => $row->updated_at,
        ];
    }
}
""")


# --- Http/Controllers/Api/V1/RecipientController.php ---
write("Http/Controllers/Api/V1/RecipientController.php", r"""<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api\V1;

use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Routing\Controller;
use Illuminate\Support\Facades\DB;
use Ramsey\Uuid\Uuid;

final class RecipientController extends Controller
{
    public function history(Request $request, string $recipientId): JsonResponse
    {
        if (!Uuid::isValid($recipientId)) {
            return response()->json(['error' => 'invalid_id', 'message' => 'Invalid UUID'], 400);
        }

        $limit = (int) $request->query('limit', 50);
        $offset = (int) $request->query('offset', 0);
        $limit = max(1, min(200, $limit));
        $offset = max(0, $offset);

        $query = DB::table('notifications')->where('recipient_id', $recipientId);

        if ($status = $request->query('status')) {
            $query->where('status', $status);
        }
        if ($channel = $request->query('channel')) {
            $query->where('channel', $channel);
        }
        if ($priority = $request->query('priority')) {
            $query->where('priority', $priority);
        }

        $total = (clone $query)->count();
        $rows = $query->orderByDesc('created_at')->limit($limit)->offset($offset)->get();

        $items = array_map(fn ($row) => [
            'id' => $row->id,
            'recipient_id' => $row->recipient_id,
            'channel' => $row->channel,
            'priority' => $row->priority,
            'payload' => json_decode($row->payload, true),
            'status' => $row->status,
            'provider' => $row->provider,
            'attempts' => (int) $row->attempts,
            'last_error' => $row->last_error,
            'provider_message_id' => $row->provider_message_id,
            'scheduled_at' => $row->scheduled_at,
            'sent_at' => $row->sent_at,
            'delivered_at' => $row->delivered_at,
            'created_at' => $row->created_at,
            'updated_at' => $row->updated_at,
        ], $rows->all());

        return response()->json([
            'recipient_id' => $recipientId,
            'total' => $total,
            'limit' => $limit,
            'offset' => $offset,
            'items' => $items,
        ]);
    }
}
""")
