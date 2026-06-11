.PHONY: help up down build logs shell migrate test test-unit test-integration psql redis-cli rabbitmq-ui lint install

COMPOSE = docker compose
PYTEST = $(COMPOSE) run --rm -T app pytest

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-25s\033[0m %s\n", $$1, $$2}'

up:
	$(COMPOSE) up -d
	@echo "API: http://localhost:8080"
	@echo "RabbitMQ UI: http://localhost:15672 (notifications/notifications)"

up-ui:
	$(COMPOSE) --profile ui up -d

down:
	$(COMPOSE) down

build:
	$(COMPOSE) build

logs:
	$(COMPOSE) logs -f

shell:
	$(COMPOSE) exec app bash

migrate:
	$(COMPOSE) exec app alembic upgrade head

test:
	$(PYTEST)

test-unit:
	$(PYTEST) tests/unit

test-integration:
	$(PYTEST) tests/integration

psql:
	$(COMPOSE) exec postgres psql -U $(DB_USER) -d $(DB_NAME)

redis-cli:
	$(COMPOSE) exec redis redis-cli

rabbitmq-ui:
	@echo "http://localhost:15672"

lint:
	$(COMPOSE) exec app ruff check .

install:
	$(COMPOSE) build
