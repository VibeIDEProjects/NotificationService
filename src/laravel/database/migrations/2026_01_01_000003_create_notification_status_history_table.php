<?php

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
