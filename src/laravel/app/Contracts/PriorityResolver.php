<?php

declare(strict_types=1);

namespace App\Contracts;

use App\Domain\Priority;

/**
 * Сопоставляет Priority конкретному топику / routing key брокера.
 */
interface PriorityResolver
{
    public function topicFor(Priority $priority): string;

    public function routingKeyFor(Priority $priority): string;
}
