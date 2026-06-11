<?php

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
