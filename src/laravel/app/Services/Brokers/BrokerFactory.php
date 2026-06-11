<?php

declare(strict_types=1);

namespace App\Services\Brokers;

use App\Contracts\MessageBroker;
use InvalidArgumentException;

/**
 * Фабрика: возвращает реализацию MessageBroker по конфигу.
 *
 * Чтобы добавить новый брокер: реализуйте MessageBroker, зарегистрируйте
 * в registerDefaults().
 */
final class BrokerFactory
{
    /** @var array<string, class-string<MessageBroker>> */
    private array $map = [];

    public function __construct()
    {
        $this->registerDefaults();
    }

    public function register(string $name, string $class): void
    {
        $this->map[$name] = $class;
    }

    public function make(?string $name = null): MessageBroker
    {
        $name ??= (string) config('notifications.broker', 'kafka');
        if (!isset($this->map[$name])) {
            throw new InvalidArgumentException("Broker not registered: {$name}");
        }
        $class = $this->map[$name];
        return app($class);
    }

    private function registerDefaults(): void
    {
        $this->map['kafka'] = KafkaBroker::class;
        $this->map['rabbitmq'] = RabbitMqBroker::class;
    }
}
