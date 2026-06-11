<?php

declare(strict_types=1);

namespace App\Contracts;

use Closure;

/**
 * Подключаемый контракт брокера сообщений.
 *
 * Реализации: App\Services\Brokers\KafkaBroker, RabbitMqBroker.
 * Выбирается через NOTIFICATIONS_BROKER (config/notifications.php).
 */
interface MessageBroker
{
    /**
     * Публикует сообщение в указанный топик (Kafka) или exchange+routing-key (RabbitMQ).
     *
     * @param  string  $topic  топик или routing key (например, "transactional", "marketing", "dlq")
     * @param  array<string,mixed>  $payload  сериализованное тело сообщения
     * @param  array<string,string>  $headers  trace_id, idempotency_key и т.д.
     */
    public function publish(string $topic, array $payload, array $headers = []): void;

    /**
     * Запускает потребление сообщений. Handler вызывается для каждого сообщения.
     * Он обязан вызвать $broker->ack() или $broker->nack() через второй аргумент.
     *
     * @param  list<string>  $topics
     */
    public function consume(array $topics, Closure $handler): void;

    public function ack(string $topic, string $messageId): void;

    public function nack(string $topic, string $messageId, bool $requeue = false): void;
}
