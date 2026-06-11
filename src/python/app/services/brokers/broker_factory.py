"""Фабрика: возвращает реализацию MessageBroker по конфигу."""

from __future__ import annotations

from app.contracts.message_broker import MessageBroker
from app.core.config import settings


class BrokerFactory:
    _registry: dict[str, type[MessageBroker]] = {}

    @classmethod
    def register(cls, name: str, broker_cls: type[MessageBroker]) -> None:
        cls._registry[name] = broker_cls

    @classmethod
    def make(cls, name: str | None = None) -> MessageBroker:
        name = name or settings.notifications_broker
        if name not in cls._registry:
            raise ValueError(f"Broker not registered: {name}")
        return cls._registry[name]()


def _register_defaults() -> None:
    from app.services.brokers.kafka_broker import KafkaBroker
    from app.services.brokers.rabbitmq_broker import RabbitMqBroker

    BrokerFactory.register("kafka", KafkaBroker)
    BrokerFactory.register("rabbitmq", RabbitMqBroker)


_register_defaults()
