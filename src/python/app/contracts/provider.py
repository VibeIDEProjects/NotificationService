"""Подключаемый контракт транспортного провайдера."""

from __future__ import annotations

from typing import Protocol

from app.domain.notification import Notification


class Provider(Protocol):
    def name(self) -> str: ...

    def send(self, notification: Notification) -> str:
        """Отправляет уведомление через шлюз.

        Возвращает provider_message_id.
        Бросает ProviderException при временной или постоянной ошибке.
        """
        raise NotImplementedError
