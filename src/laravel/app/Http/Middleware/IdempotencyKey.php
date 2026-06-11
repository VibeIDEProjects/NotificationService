<?php

declare(strict_types=1);

namespace App\Http\Middleware;

use Closure;
use Illuminate\Http\Request;
use Ramsey\Uuid\Uuid;
use Symfony\Component\HttpFoundation\Response;

/**
 * Проверяет наличие Idempotency-Key (если требуется конфигом) и генерирует
 * trace_id. Оба значения прикрепляются к запросу для downstream-слоёв.
 */
final class IdempotencyKey
{
    public function handle(Request $request, Closure $next): Response
    {
        $key = $request->header('Idempotency-Key');
        $required = (bool) config('notifications.idempotency.required', false);

        if ($required && (!$key || !Uuid::isValid((string) $key))) {
            return response()->json([
                'error' => 'idempotency_key_required',
                'message' => 'Idempotency-Key header must be a valid UUID',
                'trace_id' => $this->traceId($request),
            ], 400);
        }

        if ($key && !Uuid::isValid((string) $key)) {
            return response()->json([
                'error' => 'invalid_idempotency_key',
                'message' => 'Idempotency-Key header must be a valid UUID',
                'trace_id' => $this->traceId($request),
            ], 400);
        }

        $traceId = $request->header('X-Trace-Id') ?: Uuid::uuid4()->toString();
        $request->attributes->set('trace_id', $traceId);
        $request->attributes->set('idempotency_key', $key);

        /** @var Response $response */
        $response = $next($request);
        $response->headers->set('X-Trace-Id', $traceId);
        return $response;
    }

    private function traceId(Request $request): string
    {
        return (string) ($request->attributes->get('trace_id') ?? Uuid::uuid4()->toString());
    }
}
