<?php

declare(strict_types=1);

namespace App\Contracts;

use App\Domain\Notification;

/**
 * Подключаемый транспортный провайдер (Twilio, Sendgrid, SMPP, mock, ...).
 *
 * Провайдеры — это stateless-обёртки над реальным шлюзом. Они ОБЯЗАНЫ
 * бросать ProviderException на временных ошибках, чтобы канал мог попробовать
 * следующего провайдера в цепочке.
 */
interface Provider
{
    public function name(): string;

    /**
     * @throws ProviderException на временной или постоянной ошибке.
     */
    public function send(Notification $notification): string; // возвращает provider_message_id
}
