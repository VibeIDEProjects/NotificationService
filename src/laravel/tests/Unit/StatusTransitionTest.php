<?php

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
