<?php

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
