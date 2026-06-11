<?php

return [

    'broker' => env('NOTIFICATIONS_BROKER', 'kafka'),

    'channels' => array_filter(array_map('trim', explode(',', (string) env('NOTIFICATIONS_CHANNELS', 'sms,email')))),

    'providers' => [
        'sms' => array_filter(array_map('trim', explode(',', (string) env('NOTIFICATIONS_SMS_PROVIDERS', 'mock_sms')))),
        'email' => array_filter(array_map('trim', explode(',', (string) env('NOTIFICATIONS_EMAIL_PROVIDERS', 'mock_email')))),
        'push' => array_filter(array_map('trim', explode(',', (string) env('NOTIFICATIONS_PUSH_PROVIDERS', 'mock_push')))),
    ],

    'topic_prefix' => env('NOTIFICATIONS_TOPIC_PREFIX', 'notifications'),

    'priorities' => [
        'transactional' => (int) env('NOTIFICATIONS_TRANSACTIONAL_PARALLEL', 8),
        'critical' => (int) env('NOTIFICATIONS_CRITICAL_PARALLEL', 4),
        'marketing' => (int) env('NOTIFICATIONS_MARKETING_PARALLEL', 2),
    ],

    'default_priority' => env('NOTIFICATIONS_DEFAULT_PRIORITY', 'marketing'),

    'retry' => [
        'max_attempts' => (int) env('NOTIFICATIONS_RETRY_MAX_ATTEMPTS', 5),
        'base_delay_ms' => (int) env('NOTIFICATIONS_RETRY_BASE_DELAY_MS', 500),
        'max_delay_ms' => (int) env('NOTIFICATIONS_RETRY_MAX_DELAY_MS', 60000),
        'dlq_topic' => env('NOTIFICATIONS_DLQ_TOPIC', 'notifications.dlq'),
    ],

    'idempotency' => [
        'ttl' => (int) env('NOTIFICATIONS_IDEMPOTENCY_TTL', 86400),
        'required' => filter_var(env('NOTIFICATIONS_IDEMPOTENCY_KEY_REQUIRED', false), FILTER_VALIDATE_BOOLEAN),
        'dedup_window_sec' => (int) env('NOTIFICATIONS_DEDUP_WINDOW_SEC', 300),
    ],

    'rate_limit' => [
        'enabled' => filter_var(env('NOTIFICATIONS_RATE_LIMIT_ENABLED', true), FILTER_VALIDATE_BOOLEAN),
        'recipient_per_min' => (int) env('NOTIFICATIONS_RATE_LIMIT_RECIPIENT_PER_MIN', 10),
        'provider_per_sec' => (int) env('NOTIFICATIONS_RATE_LIMIT_PROVIDER_PER_SEC', 100),
    ],

    'mocks' => [
        'sms' => [
            'latency_ms' => (int) env('MOCK_SMS_LATENCY_MS', 50),
            'error_rate' => (float) env('MOCK_SMS_ERROR_RATE', 0),
        ],
        'email' => [
            'latency_ms' => (int) env('MOCK_EMAIL_LATENCY_MS', 80),
            'error_rate' => (float) env('MOCK_EMAIL_ERROR_RATE', 0),
        ],
    ],

    'log' => [
        'level' => env('NOTIFICATIONS_LOG_LEVEL', 'info'),
        'format' => env('NOTIFICATIONS_LOG_FORMAT', 'json'),
    ],

    'metrics' => [
        'enabled' => filter_var(env('NOTIFICATIONS_METRICS_ENABLED', true), FILTER_VALIDATE_BOOLEAN),
        'port' => (int) env('NOTIFICATIONS_METRICS_PORT', 9090),
    ],

    'kafka' => [
        'brokers' => array_filter(array_map('trim', explode(',', (string) env('KAFKA_BROKERS', 'kafka:9092')))),
        'client_id' => env('KAFKA_CLIENT_ID', 'notification-service'),
        'consumer_group' => env('KAFKA_CONSUMER_GROUP', 'notification-service'),
        'security_protocol' => env('KAFKA_SECURITY_PROTOCOL', 'PLAINTEXT'),
        'sasl' => [
            'username' => env('KAFKA_SASL_USERNAME'),
            'password' => env('KAFKA_SASL_PASSWORD'),
        ],
    ],

    'rabbitmq' => [
        'host' => env('RABBITMQ_HOST', 'rabbitmq'),
        'port' => (int) env('RABBITMQ_PORT', 5672),
        'user' => env('RABBITMQ_USER', 'notifications'),
        'password' => env('RABBITMQ_PASSWORD', 'notifications'),
        'vhost' => env('RABBITMQ_VHOST', '/'),
        'exchange' => env('RABBITMQ_EXCHANGE', 'notifications'),
        'dlx' => env('RABBITMQ_DLX', 'notifications.dlx'),
    ],
];
