.PHONY: help up down build logs shell migrate seed test test-unit test-integration psql redis-cli rabbitmq-ui lint install

COMPOSE = docker compose
PHP    = $(COMPOSE) exec -T app php
COMPOSER = $(COMPOSE) run --rm -T app composer

help:  ## Показать помощь
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-25s\033[0m %s\n", $$1, $$2}'

up:  ## Поднять все сервисы
	$(COMPOSE) up -d
	@echo "API: http://localhost:8080"
	@echo "RabbitMQ UI: http://localhost:15672 (notifications/notifications)"

up-ui:  ## Поднять с Kafka UI и RabbitMQ management
	$(COMPOSE) --profile ui up -d

down:  ## Остановить
	$(COMPOSE) down

build:  ## Пересобрать образы
	$(COMPOSE) build

logs:  ## Логи
	$(COMPOSE) logs -f

shell:  ## Shell в app
	$(COMPOSE) exec app sh

migrate:  ## Миграции
	$(PHP) artisan migrate --force

seed:  ## Сидеры
	$(PHP) artisan db:seed --force

test:  ## Все тесты
	$(PHP) artisan test

test-unit:  ## Только unit
	$(PHP) artisan test --testsuite=Unit

test-integration:  ## Только integration
	$(PHP) artisan test --testsuite=Integration

psql:  ## Подключиться к Postgres
	$(COMPOSE) exec postgres psql -U $$DB_USER -d $$DB_NAME

redis-cli:  ## Redis CLI
	$(COMPOSE) exec redis redis-cli

rabbitmq-ui:  ## Открыть RabbitMQ management
	@echo "http://localhost:15672"

lint:  ## Линт
	$(PHP) vendor/bin/pint --test

install:  ## composer install
	$(COMPOSER) install
