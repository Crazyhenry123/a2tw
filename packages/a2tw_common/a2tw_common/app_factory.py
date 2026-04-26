"""Shared application factory with CORS, pool_recycle, request ID, structured logging.

Usage in each service's main.py::

    from a2tw_common.app_factory import create_engine_with_defaults, setup_app_middleware

    engine = create_engine_with_defaults(settings.pg_dsn)
    # ... in create_app:
    setup_app_middleware(app)
"""

from __future__ import annotations

import json
import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response
from sqlalchemy.ext.asyncio import create_async_engine, AsyncEngine


def create_engine_with_defaults(dsn: str, pool_size: int = 10, max_overflow: int = 20) -> AsyncEngine:
    """Create an async engine with pool_recycle and production-safe defaults."""
    return create_async_engine(
        dsn,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_recycle=3600,
        pool_pre_ping=True,
        echo=False,
    )


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Propagate or generate X-Request-Id on every request."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("X-Request-Id", str(uuid.uuid4()))
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response


class StructuredLoggingMiddleware(BaseHTTPMiddleware):
    """Log requests as structured JSON."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = (time.perf_counter() - start) * 1000
        request_id = getattr(request.state, "request_id", "-")
        logging.getLogger("a2tw.access").info(
            json.dumps({
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round(duration_ms, 1),
                "request_id": request_id,
            })
        )
        return response


def setup_app_middleware(app: FastAPI) -> None:
    """Add standard middleware stack to a FastAPI app.

    Order matters: outermost middleware is added first.
    """
    # CORS — allow all origins in dev, configure in production
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Structured logging (wraps each request)
    app.add_middleware(StructuredLoggingMiddleware)

    # Request ID propagation (innermost — runs first)
    app.add_middleware(RequestIdMiddleware)

    # Global error handler — let HTTP exceptions (404, 405, etc.) propagate
    from starlette.exceptions import HTTPException as StarletteHTTPException

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception):
        if isinstance(exc, StarletteHTTPException):
            return JSONResponse(
                status_code=exc.status_code,
                content={"detail": exc.detail},
            )
        logging.getLogger(__name__).exception("Unhandled exception")
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "An unexpected error occurred",
                    "requestId": getattr(request.state, "request_id", str(uuid.uuid4())),
                }
            },
        )
