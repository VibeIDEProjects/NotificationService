<?php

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
