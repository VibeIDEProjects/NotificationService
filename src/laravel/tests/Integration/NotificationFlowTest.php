<?php

declare(strict_types=1);

namespace Tests\Integration;

use App\Domain\Priority;
use App\Domain\Status;
use App\Services\Brokers\BrokerFactory;
use App\Services\NotificationService;
use App\Workers\NotificationConsumer;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Tests\Support\InMemoryBroker;
use Tests\TestCase;

/**
 * Сквозной smoke-тест:
 *   NotificationService::create() → outbox → broker → consumer → status='sent'
 *
 * Использует поддельный in-memory брокер (регистрируется при загрузке).
 */
final class NotificationFlowTest extends TestCase
{
    use RefreshDatabase;

    protected function setUp(): void
    {
        parent::setUp();

        InMemoryBroker::reset();
        $this->app->make(BrokerFactory::class)
            ->register('kafka', InMemoryBroker::class);
        $this->app->make(BrokerFactory::class)
            ->register('rabbitmq', InMemoryBroker::class);
    }

    public function test_create_creates_queued_notifications_and_outbox_rows(): void
    {
        $service = $this->app->make(NotificationService::class);
        $result = $service->create(
            channel: 'sms',
            priority: Priority::Transactional,
            recipientIds: ['11111111-1111-1111-1111-111111111111'],
            payload: ['text' => 'hello'],
        );

        $this->assertCount(1, $result['notification_ids']);
        $this->assertDatabaseHas('notifications', [
            'id' => $result['notification_ids'][0],
            'status' => Status::Queued->value,
        ]);
        $this->assertDatabaseCount('outbox', 1);
    }

    public function test_full_flow_create_to_sent(): void
    {
        $service = $this->app->make(NotificationService::class);
        $result = $service->create('email', Priority::Marketing, ['11111111-1111-1111-1111-111111111111'], ['subject' => 's']);
        $notificationId = $result['notification_ids'][0];

        $service->dispatch();

        $this->assertNotEmpty(InMemoryBroker::$messages);

        $consumer = $this->app->make(NotificationConsumer::class);
        $envelope = [
            'broker' => 'in-memory',
            'topic' => 'marketing',
            'message_id' => $notificationId,
            'headers' => [],
            'payload' => InMemoryBroker::$messages[0]['payload'],
        ];
        $broker = $this->app->make(BrokerFactory::class)->make('kafka');
        $consumer->handle($envelope, $broker, 'marketing');

        $this->assertDatabaseHas('notifications', [
            'id' => $notificationId,
            'status' => Status::Sent->value,
        ]);
    }
}
