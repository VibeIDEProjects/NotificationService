"""Health-эндпоинты."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter
from fastapi.responses import ORJSONResponse
from sqlalchemy import text

from app.db.session import engine

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def live() -> dict[str, Any]:
    return {"status": "ok", "checks": []}


@router.get("/health/ready")
async def ready() -> ORJSONResponse:
    checks: dict[str, Any] = {}
    start = time.perf_counter()
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SELECT 1"))
        checks["postgres"] = {"ok": True, "latency_ms": round((time.perf_counter() - start) * 1000, 2)}
    except Exception as e:
        checks["postgres"] = {"ok": False, "error": str(e)}
    all_ok = all(c.get("ok") for c in checks.values())
    return ORJSONResponse(
        content={"status": "ok" if all_ok else "down", "checks": checks},
        status_code=200 if all_ok else 503,
    )
