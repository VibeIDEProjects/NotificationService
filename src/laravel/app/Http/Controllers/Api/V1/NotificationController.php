<?php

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
