<?php

declare(strict_types=1);

namespace App\Services;

use App\Contracts\PriorityResolver;
use App\Domain\Priority;

final class DefaultPriorityResolver implements PriorityResolver
{
    public function topicFor(Priority $priority): string
    {
        $prefix = (string) config('notifications.topic_prefix', 'notifications');
        return "{$prefix}.{$priority->value}";
    }

    public function routingKeyFor(Priority $priority): string
    {
        return $priority->value;
    }
}
