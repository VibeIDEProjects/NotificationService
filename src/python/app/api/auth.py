"""Auth-слой: API-key через ``X-API-Key``.

Простой MVP, закрывающий долг D-3 из roadmap: OpenAPI обещает ``401`` на
защищённых эндпоинтах, в коде этого не было. Использовать через FastAPI
``Security``: защищённый роут помечается
``dependencies=[Security(api_key_auth)]`` (см. ``app/api/v1/notifications.py``,
``app/api/v1/recipients.py``).

Конфигурация (ENV):
- ``NOTIFICATIONS_AUTH_ENABLED=true`` — включить проверку.
- ``NOTIFICATIONS_API_KEYS=key1,key2`` — CSV допустимых ключей.
- ``NOTIFICATIONS_AUTH_EXCLUDED_PATHS=/health/live,/health/ready`` — пути,
  которые всегда пропускаются (k8s probes).

Сейчас разграничения по scope нет — любой валидный ключ принимается
на любой защищённый эндпоинт (включая webhook delivered). Разделение
client-api / webhook — следующая итерация (см. roadmap R-3 / O-3).
"""

from __future__ import annotations

from fastapi import HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

from app.core.config import settings

# Declaring ``auto_error=False`` lets us produce a structured 401 body
# ourselves; the default behaviour would emit a 403 with FastAPI's stock
# error format.
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def api_key_auth(
    request: Request,
    x_api_key: str | None = Security(_api_key_header),
) -> None:
    """FastAPI dependency: 401 если ключ невалиден.

    - Если ``NOTIFICATIONS_AUTH_ENABLED=false`` — пропускаем всех.
    - Если эндпоинт в ``auth_excluded_paths`` — пропускаем без проверки.
    - Иначе требуем ``X-API-Key``, совпадающий с одним из
      ``NOTIFICATIONS_API_KEYS``.
    """
    if not settings.notifications_auth_enabled:
        return

    path = request.url.path
    if path in settings.auth_excluded_paths:
        return

    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "missing_api_key", "message": "Заголовок X-API-Key обязателен"},
            headers={"WWW-Authenticate": "ApiKey"},
        )

    if x_api_key not in settings.api_key_set:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "invalid_api_key", "message": "X-API-Key не распознан"},
            headers={"WWW-Authenticate": "ApiKey"},
        )
