<?php

declare(strict_types=1);

use App\Http\Controllers\Api\V1\NotificationController;
use App\Http\Controllers\Api\V1\RecipientController;
use App\Http\Controllers\HealthController;
use App\Http\Middleware\IdempotencyKey;
use Illuminate\Support\Facades\Route;

Route::get('/health/live', [HealthController::class, 'live']);
Route::get('/health/ready', [HealthController::class, 'ready']);

Route::prefix('v1')->middleware([IdempotencyKey::class])->group(function (): void {
    Route::post('/notifications', [NotificationController::class, 'store']);
    Route::get('/notifications/{id}', [NotificationController::class, 'show']);
    Route::get('/recipients/{id}/notifications', [RecipientController::class, 'history']);
});
