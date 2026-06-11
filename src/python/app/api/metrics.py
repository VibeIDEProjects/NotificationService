"""IT-4: эндпоинт ``GET /metrics`` в формате Prometheus exposition

Включается через ``NOTIFICATIONS_METRICS_ENABLED=true`` (default в
``Settings``). Содержимое ответа генерируется
``prometheus_client.generate_latest`` — сериализует все зарегистрированные
на момент вызова counter'ы / histogram'ы (включая наши доменные и любые
другие, которые FastAPI middleware мог зарегистрировать).

Путь исключён из auth в ``app/api/auth.py`` через
``NOTIFICATIONS_AUTH_EXCLUDED_PATHS`` (default), чтобы k8s
``serviceMonitor``/``podMonitor`` мог scrape'ить без X-API-Key.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

router = APIRouter(tags=["metrics"])


@router.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    """Формат Prometheus exposition (text/plain; version=0.0.4)."""
    payload = generate_latest()
    return Response(content=payload, media_type=CONTENT_TYPE_LATEST)
