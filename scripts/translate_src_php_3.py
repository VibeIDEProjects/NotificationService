"""Перевод комментариев в PHP: app/Services/Brokers/ + app/Services/Channels/."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "laravel" / "app"


def write(rel: str, content: str) -> None:
    p = SRC / rel
    p.write_text(content, encoding="utf-8")
    print(f"OK: {p.relative_to(ROOT)} ({p.stat().st_size} B)")


# --- Services/Brokers/BrokerFactory.php ---
write("Services/Brokers/BrokerFactory.php", r"""<?php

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
""")


# --- Services/Brokers/KafkaBroker.php ---
write("Services/Brokers/KafkaBroker.php", r"""<?php

declare(strict_types=1);

namespace App\Services\Brokers;

use App\Contracts\MessageBroker;
use Closure;
use Psr\Log\LoggerInterface;

/**
 * Реализация брокера Kafka. Использует mateusjunges/laravel-kafka.
 *
 * Топики auto-created брокером (auto.create.topics.enable=true в
 * docker-compose). Один топик на приоритет: notifications.transactional,
 * notifications.critical, notifications.marketing. DLQ: notifications.dlq.
 *
 * Этот класс — тонкая обёртка. Реальная работа идёт в фасаде Junges\Kafka.
 * Интерфейс намеренно совпадает с RabbitMqBroker, чтобы consumer и
 * NotificationService были broker-agnostic.
 */
final class KafkaBroker implements MessageBroker
{
    public function __construct(private readonly ?LoggerInterface $logger = null)
    {
    }

    public function publish(string $topic, array $payload, array $headers = []): void
    {
        $prefix = (string) config('notifications.topic_prefix', 'notifications');
        $fullTopic = "{$prefix}.{$topic}";

        $headersWithTrace = array_merge([
            'trace_id' => $headers['trace_id'] ?? \Ramsey\Uuid\Uuid::uuid4()->toString(),
            'published_at' => (new \DateTimeImmutable())->format(\DateTimeInterface::ATOM),
        ], $headers);

        \Junges\Kafka\Facades\Kafka::publish(config('notifications.kafka.brokers'))
            ->onTopic($fullTopic)
            ->withHeaders($headersWithTrace)
            ->withBodyKey('payload', $payload)
            ->send();

        $this->logger?->debug('broker.published', [
            'broker' => 'kafka',
            'topic' => $fullTopic,
            'trace_id' => $headersWithTrace['trace_id'],
        ]);
    }

    public function consume(array $topics, Closure $handler): void
    {
        $prefix = (string) config('notifications.topic_prefix', 'notifications');
        $fullTopics = array_map(fn (string $t) => "{$prefix}.{$t}", $topics);

        \Junges\Kafka\Facades\Kafka::consumer()
            ->subscribe(...$fullTopics)
            ->withBrokers(config('notifications.kafka.brokers'))
            ->withConsumerGroupId(config('notifications.kafka.consumer_group'))
            ->withAutoCommit(false)
            ->withHandler(function (\Junges\Kafka\Message\ConsumedMessage $message) use ($handler) {
                $topic = $message->getTopicName();
                $messageId = $message->getKey() ?? $message->getHeaders()['message_id'] ?? bin2hex(random_bytes(8));
                $headers = $message->getHeaders();
                $payload = $message->getBody()['payload'] ?? $message->getBody();

                $handler([
                    'broker' => 'kafka',
                    'topic' => $topic,
                    'message_id' => (string) $messageId,
                    'headers' => $headers,
                    'payload' => $payload,
                ], $this, $topic);
            })
            ->build()
            ->consume();
    }

    public function ack(string $topic, string $messageId): void
    {
    }

    public function nack(string $topic, string $messageId, bool $requeue = false): void
    {
    }
}
""")


# --- Services/Brokers/RabbitMqBroker.php ---
write("Services/Brokers/RabbitMqBroker.php", r"""<?php

declare(strict_types=1);

namespace App\Services\Brokers;

use App\Contracts\MessageBroker;
use Closure;
use PhpAmqpLib\Channel\AMQPChannel;
use PhpAmqpLib\Connection\AMQPStreamConnection;
use PhpAmqpLib\Message\AMQPMessage;
use Psr\Log\LoggerInterface;

/**
 * Реализация брокера RabbitMQ. Использует php-amqplib.
 *
 * Топология:
 *   - один topic exchange "notifications"
 *   - routing key = priority (transactional / critical / marketing)
 *   - 3 очереди, привязанные по routing key, каждая с x-max-priority
 *   - DLX "notifications.dlx" + DLQ
 */
final class RabbitMqBroker implements MessageBroker
{
    private ?AMQPStreamConnection $connection = null;
    private ?AMQPChannel $channel = null;

    public function __construct(private readonly ?LoggerInterface $logger = null)
    {
    }

    public function publish(string $topic, array $payload, array $headers = []): void
    {
        $channel = $this->channel();
        $exchange = (string) config('notifications.rabbitmq.exchange', 'notifications');

        $message = new AMQPMessage(
            json_encode($payload, JSON_THROW_ON_ERROR),
            [
                'content_type' => 'application/json',
                'delivery_mode' => AMQPMessage::DELIVERY_MODE_PERSISTENT,
                'message_id' => $headers['message_id'] ?? \Ramsey\Uuid\Uuid::uuid4()->toString(),
                'application_headers' => new \PhpAmqpLib\Wire\AMQPTable(array_merge([
                    'trace_id' => $headers['trace_id'] ?? \Ramsey\Uuid\Uuid::uuid4()->toString(),
                    'published_at' => (new \DateTimeImmutable())->format(\DateTimeInterface::ATOM),
                ], $headers)),
            ]
        );

        $channel->basic_publish($message, $exchange, $topic);

        $this->logger?->debug('broker.published', [
            'broker' => 'rabbitmq',
            'exchange' => $exchange,
            'routing_key' => $topic,
        ]);
    }

    public function consume(array $topics, Closure $handler): void
    {
        $channel = $this->channel();
        $exchange = (string) config('notifications.rabbitmq.exchange', 'notifications');
        $dlx = (string) config('notifications.rabbitmq.dlx', 'notifications.dlx');

        $channel->exchange_declare($exchange, 'topic', false, true, false);
        $channel->exchange_declare($dlx, 'topic', false, true, false);

        foreach ($topics as $topic) {
            $queue = "notifications.{$topic}";
            $dlq = "notifications.{$topic}.dlq";

            $channel->queue_declare($queue, false, true, false, false, false, new \PhpAmqpLib\Wire\AMQPTable([
                'x-dead-letter-exchange' => $dlx,
                'x-dead-letter-routing-key' => $topic,
                'x-max-priority' => 10,
            ]));
            $channel->queue_declare($dlq, false, true, false, false);
            $channel->queue_bind($queue, $exchange, $topic);
            $channel->queue_bind($dlq, $dlx, $topic);

            $channel->basic_qos(null, 10, null);
            $channel->basic_consume($queue, '', false, false, false, false, function (AMQPMessage $msg) use ($handler, $topic) {
                $payload = json_decode($msg->body, true, 512, JSON_THROW_ON_ERROR);
                $headers = [];
                if ($msg->has('application_headers')) {
                    $headers = $msg->get('application_headers')->getNativeData();
                }
                $messageId = (string) $msg->get('message_id');

                $handler([
                    'broker' => 'rabbitmq',
                    'topic' => $topic,
                    'message_id' => $messageId,
                    'headers' => $headers,
                    'payload' => $payload,
                    '_amqp_message' => $msg,
                ], $this, $topic);
            });
        }

        while ($channel->is_consuming()) {
            $channel->wait();
        }
    }

    public function ack(string $topic, string $messageId): void
    {
    }

    public function nack(string $topic, string $messageId, bool $requeue = false): void
    {
    }

    private function channel(): AMQPChannel
    {
        if ($this->channel !== null) {
            return $this->channel;
        }
        $this->connection = new AMQPStreamConnection(
            (string) config('notifications.rabbitmq.host', 'rabbitmq'),
            (int) config('notifications.rabbitmq.port', 5672),
            (string) config('notifications.rabbitmq.user', 'notifications'),
            (string) config('notifications.rabbitmq.password', 'notifications'),
            (string) config('notifications.rabbitmq.vhost', '/'),
        );
        $this->channel = $this->connection->channel();
        return $this->channel;
    }

    public function __destruct()
    {
        $this->channel?->close();
        $this->connection?->close();
    }
}
""")


# --- Services/Channels/BaseChannel.php ---
write("Services/Channels/BaseChannel.php", r"""<?php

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
""")


# --- Services/Channels/ChannelRegistry.php ---
write("Services/Channels/ChannelRegistry.php", r"""<?php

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
""")


# --- Services/Channels/EmailChannel.php ---
write("Services/Channels/EmailChannel.php", r"""<?php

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
""")


# --- Services/Channels/SmsChannel.php ---
write("Services/Channels/SmsChannel.php", r"""<?php

declare(strict_types=1);

namespace App\Services\Channels;

use App\Contracts\Provider;
use Psr\Log\LoggerInterface;

final class SmsChannel extends BaseChannel
{
    /** @param list<Provider> $providers */
    public function __construct(array $providers, ?LoggerInterface $logger = null)
    {
        parent::__construct($providers, $logger);
    }

    public function name(): string
    {
        return 'sms';
    }
}
""")
