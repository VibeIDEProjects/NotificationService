<?php

declare(strict_types=1);

namespace App\Services\Channels;

use App\Contracts\Channel;
use App\Contracts\Provider;
use App\Domain\ProviderException;
use Illuminate\Contracts\Container\Container;

/**
 * Реестр каналов — резолвит канал по имени и отправляет через сконфигурированную
 * цепочку провайдеров.
 */
final class ChannelRegistry
{
    /** @var array<string, Channel> */
    private array $channels = [];

    public function __construct(private readonly Container $container)
    {
        $this->registerDefaults();
    }

    public function register(string $name, Channel $channel): void
    {
        $this->channels[$name] = $channel;
    }

    public function get(string $name): Channel
    {
        if (!isset($this->channels[$name])) {
            throw new \InvalidArgumentException("Channel not registered: {$name}");
        }
        return $this->channels[$name];
    }

    public function has(string $name): bool
    {
        return isset($this->channels[$name]);
    }

    /**
     * @return list<string>
     */
    public function names(): array
    {
        return array_keys($this->channels);
    }

    private function registerDefaults(): void
    {
        $this->register('sms', new SmsChannel(
            $this->resolveProviders('sms'),
        ));
        $this->register('email', new EmailChannel(
            $this->resolveProviders('email'),
        ));
    }

    /**
     * @return list<Provider>
     */
    private function resolveProviders(string $channel): array
    {
        $chain = (array) config("notifications.providers.{$channel}", []);
        $providers = [];
        foreach ($chain as $name) {
            $abstract = "notifications.providers.{$channel}.{$name}";
            $providers[] = $this->container->make($abstract);
        }
        return $providers;
    }
}
