<?php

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
