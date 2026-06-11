<?php

declare(strict_types=1);

namespace App\Domain;

/**
 * Приоритет определяет routing key/топик и размер пула консьюмеров.
 *
 * Больший вес = выше приоритет. Транзакционные уведомления обходят
 * очереди и отправляются первыми.
 */
enum Priority: string
{
    case Transactional = 'transactional';
    case Critical = 'critical';
    case Marketing = 'marketing';

    public function weight(): int
    {
        return match ($this) {
            self::Transactional => 100,
            self::Critical => 50,
            self::Marketing => 10,
        };
    }

    public function topicKey(): string
    {
        return $this->value;
    }
}
