<?php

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
