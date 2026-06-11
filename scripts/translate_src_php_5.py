"""Перевод комментариев в PHP: Console/Commands/ + Providers/ + Migrations/."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "laravel" / "app"


def write(rel: str, content: str) -> None:
    p = SRC / rel
    p.write_text(content, encoding="utf-8")
    print(f"OK: {p.relative_to(ROOT)} ({p.stat().st_size} B)")


# --- Console/Commands/ConsumeNotificationsCommand.php ---
write("Console/Commands/ConsumeNotificationsCommand.php", r"""<?php

declare(strict_types=1);

namespace App\Console\Commands;

use App\Workers\NotificationConsumer;
use Illuminate\Console\Command;

final class ConsumeNotificationsCommand extends Command
{
    protected $signature = 'notifications:consume
                            {--priority= : Filter by priority (transactional|critical|marketing)}';

    protected $description = 'Run the notification consumer (long-running)';

    public function handle(NotificationConsumer $consumer): int
    {
        $this->info('Starting notification consumer...');
        $consumer->run($this->option('priority'));
        return self::SUCCESS;
    }
}
""")


# --- Console/Commands/DispatchOutboxCommand.php ---
write("Console/Commands/DispatchOutboxCommand.php", r"""<?php

declare(strict_types=1);

namespace App\Console\Commands;

use App\Services\NotificationService;
use Illuminate\Console\Command;

final class DispatchOutboxCommand extends Command
{
    protected $signature = 'notifications:dispatch
                            {--batch=100 : Max rows to publish per tick}';

    protected $description = 'Publish pending outbox rows to the broker';

    public function handle(NotificationService $service): int
    {
        $published = $service->dispatch((int) $this->option('batch'));
        $this->info("Published {$published} outbox rows");
        return self::SUCCESS;
    }
}
""")


# --- Providers/NotificationServiceProvider.php ---
write("Providers/NotificationServiceProvider.php", r"""<?php

declare(strict_types=1);

namespace App\Providers;

use App\Contracts\IdempotencyStore;
use App\Contracts\MessageBroker;
use App\Contracts\PriorityResolver;
use App\Contracts\RateLimiter;
use App\Contracts\RetryPolicy;
use App\Services\Brokers\BrokerFactory;
use App\Services\Brokers\KafkaBroker;
use App\Services\Brokers\RabbitMqBroker;
use App\Services\Channels\ChannelRegistry;
use App\Services\DefaultPriorityResolver;
use App\Services\ExponentialBackoffRetryPolicy;
use App\Services\IdempotencyService;
use App\Services\NotificationService;
use App\Services\Providers\MockEmailProvider;
use App\Services\Providers\MockSmsProvider;
use App\Services\RedisRateLimiter;
use App\Workers\NotificationConsumer;
use Illuminate\Support\ServiceProvider;

final class NotificationServiceProvider extends ServiceProvider
{
    public function register(): void
    {
        $this->app->singleton(BrokerFactory::class);

        $this->app->bind(MessageBroker::class, function ($app) {
            return $app->make(BrokerFactory::class)->make();
        });

        $this->app->bind(KafkaBroker::class);
        $this->app->bind(RabbitMqBroker::class);

        $this->app->bind('notifications.providers.sms.mock_sms', function ($app) {
            $cfg = (array) config('notifications.mocks.sms', []);
            return new MockSmsProvider(
                (int) ($cfg['latency_ms'] ?? 50),
                (float) ($cfg['error_rate'] ?? 0),
            );
        });

        $this->app->bind('notifications.providers.email.mock_email', function ($app) {
            $cfg = (array) config('notifications.mocks.email', []);
            return new MockEmailProvider(
                (int) ($cfg['latency_ms'] ?? 80),
                (float) ($cfg['error_rate'] ?? 0),
            );
        });

        $this->app->singleton(ChannelRegistry::class);

        $this->app->bind(PriorityResolver::class, DefaultPriorityResolver::class);
        $this->app->bind(IdempotencyStore::class, IdempotencyService::class);
        $this->app->bind(RateLimiter::class, RedisRateLimiter::class);

        $this->app->bind(RetryPolicy::class, function () {
            return new ExponentialBackoffRetryPolicy(
                (int) config('notifications.retry.max_attempts', 5),
                (int) config('notifications.retry.base_delay_ms', 500),
                (int) config('notifications.retry.max_delay_ms', 60000),
            );
        });

        $this->app->singleton(NotificationService::class);
        $this->app->singleton(NotificationConsumer::class);
    }
}
""")


# --- database/migrations/2026_01_01_000001_create_recipients_table.php ---
# Миграции пишем в src/laravel/database/migrations/ (не в app/).
LARAVEL_ROOT = ROOT / "src" / "laravel"


def write_laravel(rel: str, content: str) -> None:
    p = LARAVEL_ROOT / rel
    p.write_text(content, encoding="utf-8")
    print(f"OK: {p.relative_to(ROOT)} ({p.stat().st_size} B)")


write_laravel("database/migrations/2026_01_01_000001_create_recipients_table.php", r"""<?php

declare(strict_types=1);

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::create('recipients', function (Blueprint $table) {
            $table->uuid('id')->primary();
            $table->string('phone', 32)->nullable()->index();
            $table->string('email')->nullable()->index();
            $table->jsonb('preferences')->default('{}');
            $table->string('timezone', 64)->default('UTC');
            $table->timestamps();
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('recipients');
    }
};
""")


write_laravel("database/migrations/2026_01_01_000002_create_notifications_table.php", r"""<?php

declare(strict_types=1);

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        // Убеждаемся, что pgcrypto доступен для digest()
        DB::statement('CREATE EXTENSION IF NOT EXISTS pgcrypto');

        Schema::create('notifications', function (Blueprint $table) {
            $table->uuid('id')->primary();
            $table->uuid('recipient_id')->nullable();
            $table->string('channel', 32);
            $table->string('priority', 32);
            $table->jsonb('payload');
            $table->uuid('idempotency_key')->nullable();
            $table->string('status', 32);
            $table->string('provider', 64)->nullable();
            $table->integer('attempts')->default(0);
            $table->text('last_error')->nullable();
            $table->string('provider_message_id', 128)->nullable();
            $table->timestamp('scheduled_at')->nullable();
            $table->timestamp('sent_at')->nullable();
            $table->timestamp('delivered_at')->nullable();
            $table->timestamps();

            $table->index(['recipient_id', 'created_at']);
            $table->index(['status', 'priority']);
            $table->index('idempotency_key');
        });

        // Сгенерированный hash payload для дедупликации
        DB::statement("
            ALTER TABLE notifications
            ADD COLUMN payload_hash VARCHAR(64) GENERATED ALWAYS AS (
                encode(digest(payload::text, 'sha256'), 'hex')
            ) STORED
        ");

        // Уникальный constraint дедупликации по временному окну (1 минута)
        DB::statement("
            CREATE UNIQUE INDEX notifications_dedup_uidx
            ON notifications (recipient_id, channel, payload_hash, date_trunc('minute', created_at))
        ");

        if (Schema::hasTable('recipients')) {
            Schema::table('notifications', function (Blueprint $table) {
                $table->foreign('recipient_id')
                    ->references('id')->on('recipients')
                    ->nullOnDelete();
            });
        }
    }

    public function down(): void
    {
        Schema::dropIfExists('notifications');
    }
};
""")


write_laravel("database/migrations/2026_01_01_000003_create_notification_status_history_table.php", r"""<?php

declare(strict_types=1);

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::create('notification_status_history', function (Blueprint $table) {
            $table->bigIncrements('id');
            $table->uuid('notification_id');
            $table->string('from_status', 32)->nullable();
            $table->string('to_status', 32);
            $table->jsonb('meta')->default('{}');
            $table->timestamp('created_at')->useCurrent();

            $table->index('notification_id');
            $table->foreign('notification_id')
                ->references('id')->on('notifications')
                ->cascadeOnDelete();
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('notification_status_history');
    }
};
""")


write_laravel("database/migrations/2026_01_01_000004_create_outbox_table.php", r"""<?php

declare(strict_types=1);

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::create('outbox', function (Blueprint $table) {
            $table->bigIncrements('id');
            $table->uuid('aggregate_id')->index();
            $table->string('event_type', 64);
            $table->jsonb('payload');
            $table->timestamp('published_at')->nullable();
            $table->integer('attempts')->default(0);
            $table->text('last_error')->nullable();
            $table->timestamp('created_at')->useCurrent();

            $table->index(['published_at', 'created_at']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('outbox');
    }
};
""")


write_laravel("database/migrations/2026_01_01_000005_create_idempotency_keys_table.php", r"""<?php

declare(strict_types=1);

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::create('idempotency_keys', function (Blueprint $table) {
            $table->string('key', 64)->primary();
            $table->uuid('recipient_id')->nullable();
            $table->jsonb('notification_ids');
            $table->string('payload_hash', 64);
            $table->timestamp('expires_at')->index();
            $table->timestamp('created_at')->useCurrent();
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('idempotency_keys');
    }
};
""")
