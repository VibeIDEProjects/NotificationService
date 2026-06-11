<?php

declare(strict_types=1);

namespace App\Console\Commands;

use App\Services\NotificationService;
use Illuminate\Console\Command;

final class DispatchOutboxCommand extends Command
{
    protected $signature = 'notifications:dispatch
                            {--batch=100 : Макс. строк за один тик}';

    protected $description = 'Опубликовать pending outbox-строки в брокер';

    public function handle(NotificationService $service): int
    {
        $published = $service->dispatch((int) $this->option('batch'));
        $this->info("Опубликовано outbox-строк: {$published}");
        return self::SUCCESS;
    }
}
