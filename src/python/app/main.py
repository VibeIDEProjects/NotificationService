"""Точка входа FastAPI-приложения."""

from __future__ import annotations

import logging
import sys

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import ORJSONResponse

from app.api.v1 import notifications as notifications_v1
from app.api.v1 import recipients as recipients_v1
from app.api import health
from app.core.config import settings


def _configure_logging() -> None:
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level)
    if settings.log_format == "json":
        structlog.configure(
            processors=[
                structlog.contextvars.merge_contextvars,
                structlog.processors.add_log_level,
                structlog.processors.TimeStamper(fmt="iso"),
                structlog.processors.StackInfoRenderer(),
                structlog.processors.format_exc_info,
                structlog.processors.JSONRenderer(),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(level),
            logger_factory=structlog.PrintLoggerFactory(),
            cache_logger_on_first_use=True,
        )


_configure_logging()
log = structlog.get_logger("notification_service")

app = FastAPI(
    title="Notification Service",
    version="0.1.0",
    default_response_class=ORJSONResponse,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(notifications_v1.router, prefix="/api/v1")
app.include_router(recipients_v1.router, prefix="/api/v1")

# IT-4: /metrics endpoint, gated by NOTIFICATIONS_METRICS_ENABLED.
# Mounted at the top level (not under /api/v1) — that's the convention
# for Prometheus scrape targets.
if settings.notifications_metrics_enabled:
    from app.api.metrics import router as metrics_router

    app.include_router(metrics_router)
    log.info("metrics.endpoint_enabled path=/metrics")


@app.on_event("startup")
async def on_startup() -> None:
    log.info("service.startup", broker=settings.notifications_broker)


@app.on_event("shutdown")
async def on_shutdown() -> None:
    log.info("service.shutdown")
