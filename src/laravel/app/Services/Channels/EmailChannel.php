<?php

declare(strict_types=1);

namespace App\Services\Channels;

use App\Contracts\Provider;
use Psr\Log\LoggerInterface;

final class EmailChannel extends BaseChannel
{
    /** @param list<Provider> $providers */
    public function __construct(array $providers, ?LoggerInterface $logger = null)
    {
        parent::__construct($providers, $logger);
    }

    public function name(): string
    {
        return 'email';
    }
}
