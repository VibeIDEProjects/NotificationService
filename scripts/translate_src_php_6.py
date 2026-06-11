"""Перевод комментариев в PHP: tests/."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
LARAVEL = ROOT / "src" / "laravel"


def write(rel: str, content: str) -> None:
    p = LARAVEL / rel
    p.write_text(content, encoding="utf-8")
    print(f"OK: {p.relative_to(ROOT)} ({p.stat().st_size} B)")


# --- tests/TestCase.php ---
write("tests/TestCase.php", r"""<?php

declare(strict_types=1);

namespace Tests;

use Illuminate\Foundation\Testing\TestCase as BaseTestCase;

abstract class TestCase extends BaseTestCase
{
    use CreatesApplication;
}
""")


# --- tests/CreatesApplication.php ---
write("tests/CreatesApplication.php", r"""<?php

declare(strict_types=1);

namespace Tests;

use Illuminate\Contracts\Console\Kernel;

trait CreatesApplication
{
    public function createApplication()
    {
        $app = require __DIR__ . '/../bootstrap/app.php';
        $app->make(Kernel::class)->bootstrap();
        return $app;
    }
}
""")


# --- tests/Unit/PriorityWeightTest.php ---
write("tests/Unit/PriorityWeightTest.php", r"""<?php

declare(strict_types=1);

namespace Tests\Unit;

use App\Domain\Priority;
use PHPUnit\Framework\TestCase;

final class PriorityWeightTest extends TestCase
{
    public function test_priority_weights(): void
    {
        $this->assertGreaterThan(Priority::Critical->weight(), Priority::Transactional->weight());
        $this->assertGreaterThan(Priority::Marketing->weight(), Priority::Critical->weight());
    }

    public function test_topic_key_matches_value(): void
    {
        $this->assertSame('transactional', Priority::Transactional->topicKey());
        $this->assertSame('critical', Priority::Critical->topicKey());
        $this->assertSame('marketing', Priority::Marketing->topicKey());
    }
}
""")


# --- tests/Unit/RetryPolicyTest.php ---
write("tests/Unit/RetryPolicyTest.php", r"""<?php

declare(strict_types=1);

namespace Tests\Unit;

use App\Services\ExponentialBackoffRetryPolicy;
use PHPUnit\Framework\TestCase;

final class RetryPolicyTest extends TestCase
{
    public function test_exponential_growth(): void
    {
        $policy = new ExponentialBackoffRetryPolicy(maxAttempts: 5, baseDelayMs: 100, maxDelayMs: 10000);
        $this->assertSame(100, $policy->delayMs(1));
        $this->assertSame(200, $policy->delayMs(2));
        $this->assertSame(400, $policy->delayMs(3));
        $this->assertSame(800, $policy->delayMs(4));
        $this->assertSame(1600, $policy->delayMs(5));
    }

    public function test_capped_by_max(): void
    {
        $policy = new ExponentialBackoffRetryPolicy(maxAttempts: 20, baseDelayMs: 1000, maxDelayMs: 5000);
        $this->assertSame(5000, $policy->delayMs(10));
    }

    public function test_give_up_after_max(): void
    {
        $policy = new ExponentialBackoffRetryPolicy(maxAttempts: 3, baseDelayMs: 100, maxDelayMs: 1000);
        $this->assertFalse($policy->shouldGiveUp(3));
        $this->assertTrue($policy->shouldGiveUp(4));
    }
}
""")


# --- tests/Unit/StatusTransitionTest.php ---
write("tests/Unit/StatusTransitionTest.php", r"""<?php

declare(strict_types=1);

namespace Tests\Unit;

use App\Domain\Status;
use PHPUnit\Framework\TestCase;

final class StatusTransitionTest extends TestCase
{
    public function test_terminal_statuses(): void
    {
        $this->assertTrue(Status::Delivered->isTerminal());
        $this->assertTrue(Status::Failed->isTerminal());
        $this->assertFalse(Status::Queued->isTerminal());
        $this->assertFalse(Status::Sent->isTerminal());
    }

    public function test_valid_transitions(): void
    {
        $this->assertTrue(Status::Queued->canTransitionTo(Status::Sent));
        $this->assertTrue(Status::Queued->canTransitionTo(Status::Failed));
        $this->assertTrue(Status::Sent->canTransitionTo(Status::Delivered));
        $this->assertTrue(Status::Sent->canTransitionTo(Status::Failed));
    }

    public function test_invalid_transitions(): void
    {
        $this->assertFalse(Status::Delivered->canTransitionTo(Status::Queued));
        $this->assertFalse(Status::Failed->canTransitionTo(Status::Sent));
        $this->assertFalse(Status::Sent->canTransitionTo(Status::Queued));
    }
}
""")


# --- tests/Support/InMemoryBroker.php ---
write("tests/Support/InMemoryBroker.php", r"""<?php

declare(strict_types=1);

namespace Tests\Support;

use App\Contracts\MessageBroker;
use Closure;

class StopConsuming extends \RuntimeException
{
}

/**
 * In-memory брокер для тестов. Хранит опубликованные сообщения и подаёт
 * их консьюмерам по порядку. После первого сообщения бросает StopConsuming.
 */
final class InMemoryBroker implements MessageBroker
{
    /** @var list<array{topic:string,payload:array,headers:array,id:string}> */
    public static array $messages = [];

    public function publish(string $topic, array $payload, array $headers = []): void
    {
        self::$messages[] = [
            'topic' => $topic,
            'payload' => $payload,
            'headers' => $headers,
            'id' => $headers['message_id'] ?? bin2hex(random_bytes(8)),
        ];
    }

    public function consume(array $topics, Closure $handler): void
    {
        foreach (self::$messages as $msg) {
            if (!in_array($msg['topic'], $topics, true)) {
                continue;
            }
            $handler([
                'broker' => 'in-memory',
                'topic' => $msg['topic'],
                'message_id' => $msg['id'],
                'headers' => $msg['headers'],
                'payload' => $msg['payload'],
            ], $this, $msg['topic']);
            throw new StopConsuming();
        }
    }

    public function ack(string $topic, string $messageId): void
    {
    }

    public function nack(string $topic, string $messageId, bool $requeue = false): void
    {
    }

    public static function reset(): void
    {
        self::$messages = [];
    }
}
""")


# --- tests/Integration/NotificationFlowTest.php ---
write("tests/Integration/NotificationFlowTest.php", r"""<?php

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
""")
