<?php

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
