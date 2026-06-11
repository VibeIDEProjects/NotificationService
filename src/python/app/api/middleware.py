"""Middleware: проброс trace_id, валидация Idempotency-Key."""

from __future__ import annotations

import uuid
from typing import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import ORJSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings


class TraceAndIdempotencyMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        trace_id = request.headers.get("X-Trace-Id") or str(uuid.uuid4())
        request.state.trace_id = trace_id

        key = request.headers.get("Idempotency-Key")
        if key is not None:
            try:
                UUID(key)
            except ValueError:
                return ORJSONResponse(
                    {
                        "error": "invalid_idempotency_key",
                        "message": "Idempotency-Key должен быть валидным UUID",
                        "trace_id": trace_id,
                    },
                    status_code=400,
                )
        request.state.idempotency_key = key

        response = await call_next(request)
        response.headers["X-Trace-Id"] = trace_id
        return response
