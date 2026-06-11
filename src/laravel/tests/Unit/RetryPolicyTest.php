<?php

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
