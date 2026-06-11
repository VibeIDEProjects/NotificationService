<?php

declare(strict_types=1);

namespace App\Providers;

use App\Contracts\IdempotencyStore;
use App\Contracts\MessageBroker;
use App\Contracts\PriorityResolver;
use App\Contracts\RateLimiter;
use App\Contracts\RetryPolicy;
use App\Services\Brokers\BrokerFactory;
use App\Services\Brokers\KafkaBroker;
use App\Services\Brokers\RabbitMqBroker;
use App\Services\Channels\ChannelRegistry;
use App\Services\DefaultPriorityResolver;
use App\Services\ExponentialBackoffRetryPolicy;
use App\Services\IdempotencyService;
use App\Services\NotificationService;
use App\Services\Providers\MockEmailProvider;
use App\Services\Providers\MockSmsProvider;
use App\Services\RedisRateLimiter;
use App\Workers\NotificationConsumer;
use Illuminate\Support\ServiceProvider;

final class NotificationServiceProvider extends ServiceProvider
{
    public function register(): void
    {
        $this->app->singleton(BrokerFactory::class);

        $this->app->bind(MessageBroker::class, function ($app) {
            return $app->make(BrokerFactory::class)->make();
        });

        $this->app->bind(KafkaBroker::class);
        $this->app->bind(RabbitMqBroker::class);

        $this->app->bind('notifications.providers.sms.mock_sms', function ($app) {
            $cfg = (array) config('notifications.mocks.sms', []);
            return new MockSmsProvider(
                (int) ($cfg['latency_ms'] ?? 50),
                (float) ($cfg['error_rate'] ?? 0),
            );
        });

        $this->app->bind('notifications.providers.email.mock_email', function ($app) {
            $cfg = (array) config('notifications.mocks.email', []);
            return new MockEmailProvider(
                (int) ($cfg['latency_ms'] ?? 80),
                (float) ($cfg['error_rate'] ?? 0),
            );
        });

        $this->app->singleton(ChannelRegistry::class);

        $this->app->bind(PriorityResolver::class, DefaultPriorityResolver::class);
        $this->app->bind(IdempotencyStore::class, IdempotencyService::class);
        $this->app->bind(RateLimiter::class, RedisRateLimiter::class);

        $this->app->bind(RetryPolicy::class, function () {
            return new ExponentialBackoffRetryPolicy(
                (int) config('notifications.retry.max_attempts', 5),
                (int) config('notifications.retry.base_delay_ms', 500),
                (int) config('notifications.retry.max_delay_ms', 60000),
            );
        });

        $this->app->singleton(NotificationService::class);
        $this->app->singleton(NotificationConsumer::class);
    }
}
