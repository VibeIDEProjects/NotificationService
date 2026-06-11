<?php

declare(strict_types=1);

namespace App\Services\Channels;

use App\Contracts\Channel;
use App\Contracts\DispatchResult;
use App\Contracts\Provider;
use App\Domain\Notification;
use App\Domain\ProviderException;
use Psr\Log\LoggerInterface;

/**
 * Общая логика отправки для всех каналов. Подклассы объявляют только своё имя.
 */
abstract class BaseChannel implements Channel
{
    /** @param list<Provider> $providers */
    public function __construct(
        protected readonly array $providers,
        protected readonly ?LoggerInterface $logger = null,
    ) {
    }

    public function send(Notification $notification): DispatchResult
    {
        if (empty($this->providers)) {
            return DispatchResult::fail('No providers configured for channel ' . $this->name());
        }

        $lastError = null;
        foreach ($this->providers as $provider) {
            try {
                $messageId = $provider->send($notification);
                $this->logger?->info('notification.sent', [
                    'notification_id' => $notification->id,
                    'channel' => $this->name(),
                    'provider' => $provider->name(),
                    'provider_message_id' => $messageId,
                ]);
                return DispatchResult::ok($provider->name(), $messageId);
            } catch (ProviderException $e) {
                $lastError = $e->getMessage();
                $this->logger?->warning('notification.provider_failed', [
                    'notification_id' => $notification->id,
                    'channel' => $this->name(),
                    'provider' => $provider->name(),
                    'error' => $lastError,
                ]);
            }
        }

        return DispatchResult::fail($lastError ?? 'all providers failed');
    }
}
