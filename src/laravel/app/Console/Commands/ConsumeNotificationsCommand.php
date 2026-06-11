<?php

declare(strict_types=1);

namespace App\Console\Commands;

use App\Workers\NotificationConsumer;
use Illuminate\Console\Command;

final class ConsumeNotificationsCommand extends Command
{
    protected $signature = 'notifications:consume
                            {--priority= : Фильтр по приоритету (transactional|critical|marketing)}';

    protected $description = 'Запустить consumer уведомлений (долгоживущий процесс)';

    public function handle(NotificationConsumer $consumer): int
    {
        $this->info('Запуск consumer-а уведомлений...');
        $consumer->run($this->option('priority'));
        return self::SUCCESS;
    }
}
