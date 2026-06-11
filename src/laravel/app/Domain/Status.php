<?php

declare(strict_types=1);

namespace App\Domain;

/**
 * Жизненный цикл уведомления.
 *
 *   QUEUED ──▶ SENT ──▶ DELIVERED   (терминальный успех)
 *      │         │
 *      │         └────▶ FAILED       (терминальная ошибка)
 *      └────────────────▶ FAILED
 */
enum Status: string
{
    case Queued = 'queued';
    case Sent = 'sent';
    case Delivered = 'delivered';
    case Failed = 'failed';

    public function isTerminal(): bool
    {
        return match ($this) {
            self::Delivered, self::Failed => true,
            self::Queued, self::Sent => false,
        };
    }

    public function canTransitionTo(self $next): bool
    {
        return match ([$this, $next]) {
            [self::Queued, self::Sent],
            [self::Queued, self::Failed],
            [self::Sent, self::Delivered],
            [self::Sent, self::Failed] => true,
            default => false,
        };
    }
}
