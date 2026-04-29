"""Audit & Governance Service -- FastAPI application."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
import redis.asyncio as aioredis

from a2tw_common.app_factory import create_engine_with_defaults, setup_app_middleware
from app.config import settings

logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format='{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","message":"%(message)s"}',
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    try:
        engine = create_engine_with_defaults(
            settings.pg_dsn, pool_size=5, max_overflow=10
        )
        session_factory = async_sessionmaker(
            bind=engine, class_=AsyncSession, expire_on_commit=False
        )
        redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)

        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.redis = redis_client
        # In-memory stores for MVP
        app.state.budgets = {}  # budget_id -> budget dict

        logger.info(
            "Audit & Governance Service started on port %d", settings.service_port
        )
    except Exception:
        logger.exception(
            "Failed to initialize Audit & Governance Service connections"
        )
        raise

    yield

    # Shutdown
    await redis_client.aclose()
    await engine.dispose()
    logger.info("Audit & Governance Service stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Audit & Governance Service", version="1.0.0", lifespan=lifespan
    )
    setup_app_middleware(app)

    from app.routers import (
        health, audit, usage, cost, permission_requests, compliance,
        package_escalations,
    )

    app.include_router(health.router)
    app.include_router(audit.router, prefix="/api/v1")
    app.include_router(usage.router, prefix="/api/v1")
    app.include_router(cost.router, prefix="/api/v1")
    app.include_router(permission_requests.router, prefix="/api/v1")
    app.include_router(compliance.router, prefix="/api/v1")
    app.include_router(package_escalations.router, prefix="/api/v1")

    return app


app = create_app()
