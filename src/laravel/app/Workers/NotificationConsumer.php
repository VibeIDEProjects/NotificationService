<?php

declare(strict_types=1);

namespace App\Workers;

use App\Contracts\MessageBroker;
use App\Contracts\RetryPolicy;
use App\Domain\Priority;
use App\Domain\Status;
use App\Services\Brokers\BrokerFactory;
use App\Services\Channels\ChannelRegistry;
use Illuminate\Support\Facades\DB;
use PhpAmqpLib\Message\AMQPMessage;
use Psr\Log\LoggerInterface;

/**
 * Долгоживущий consumer. Читает из брокера, отправляет через ChannelRegistry,
 * обновляет статус уведомления, обрабатывает retry/DLQ.
 *
 * Запускается: `php artisan notifications:consume`
 */
final class NotificationConsumer
{
    public function __construct(
        private readonly BrokerFactory $brokerFactory,
        private readonly ChannelRegistry $channels,
        private readonly RetryPolicy $retryPolicy,
        private readonly ?LoggerInterface $logger = null,
    ) {
    }

    public function run(?string $priorityFilter = null): void
    {
        $broker = $this->brokerFactory->make();
        $topics = $priorityFilter !== null
            ? [$priorityFilter]
            : ['transactional', 'critical', 'marketing'];

        $broker->consume($topics, function (array $envelope, MessageBroker $broker, string $topic) {
            $this->handle($envelope, $broker, $topic);
        });
    }

    public function handle(array $envelope, MessageBroker $broker, string $topic): void
    {
        $payload = $envelope['payload'];
        $messageId = $envelope['message_id'];
        $headers = $envelope['headers'];

        $notificationId = $payload['notification_id'] ?? $messageId;

        $row = DB::table('notifications')
            ->where('id', $notificationId)
            ->lockForUpdate()
            ->first();

        if ($row === null) {
            $this->ack($envelope, $broker);
            return;
        }
        if ($row->status === Status::Delivered->value || $row->status === Status::Failed->value) {
            $this->ack($envelope, $broker);
            return;
        }

        $attempts = (int) $row->attempts + 1;

        $channel = $this->channels->get($row->channel);
        $notification = new \App\Domain\Notification(
            id: $row->id,
            recipientId: $row->recipient_id,
            channel: $row->channel,
            priority: Priority::from($row->priority),
            payload: json_decode($row->payload, true, 512, JSON_THROW_ON_ERROR),
            idempotencyKey: $row->idempotency_key,
            status: Status::from($row->status),
            attempts: $attempts,
        );

        $result = $channel->send($notification);

        if ($result->success) {
            DB::table('notifications')->where('id', $notificationId)->update([
                'status' => Status::Sent->value,
                'provider' => $result->providerName,
                'provider_message_id' => $result->providerMessageId,
                'sent_at' => now(),
                'attempts' => $attempts,
                'updated_at' => now(),
            ]);
            $this->logStatusTransition($notificationId, $row->status, Status::Sent->value, $result->providerName);
            $this->ack($envelope, $broker);
        } else {
            if ($this->retryPolicy->shouldGiveUp($attempts)) {
                DB::table('notifications')->where('id', $notificationId)->update([
                    'status' => Status::Failed->value,
                    'last_error' => $result->error,
                    'attempts' => $attempts,
                    'updated_at' => now(),
                ]);
                $broker->publish('dlq', $payload, ['message_id' => $messageId, 'final_error' => (string) $result->error]);
                $this->logStatusTransition($notificationId, $row->status, Status::Failed->value, null, $result->error);
                $this->ack($envelope, $broker);
            } else {
                DB::table('notifications')->where('id', $notificationId)->update([
                    'attempts' => $attempts,
                    'last_error' => $result->error,
                    'updated_at' => now(),
                ]);
                usleep((int) ($this->retryPolicy->delayMs($attempts) * 1000));
                $this->nack($envelope, $broker, requeue: true);
            }
        }
    }

    private function ack(array $envelope, MessageBroker $broker): void
    {
        $broker->ack($envelope['topic'], $envelope['message_id']);
        if (isset($envelope['_amqp_message']) && $envelope['_amqp_message'] instanceof AMQPMessage) {
            $envelope['_amqp_message']->ack();
        }
    }

    private function nack(array $envelope, MessageBroker $broker, bool $requeue): void
    {
        $broker->nack($envelope['topic'], $envelope['message_id'], $requeue);
        if (isset($envelope['_amqp_message']) && $envelope['_amqp_message'] instanceof AMQPMessage) {
            $envelope['_amqp_message']->nack($requeue);
        }
    }

    private function logStatusTransition(string $notificationId, ?string $from, string $to, ?string $provider = null, ?string $error = null): void
    {
        DB::table('notification_status_history')->insert([
            'notification_id' => $notificationId,
            'from_status' => $from,
            'to_status' => $to,
            'meta' => json_encode(array_filter(['provider' => $provider, 'error' => $error]), JSON_THROW_ON_ERROR),
            'created_at' => now(),
        ]);
        $this->logger?->info('notification.status_changed', [
            'notification_id' => $notificationId,
            'from' => $from,
            'to' => $to,
            'provider' => $provider,
            'error' => $error,
        ]);
    }
}
