<?php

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
