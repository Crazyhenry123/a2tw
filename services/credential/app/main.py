"""Credential & Resource Service -- FastAPI application."""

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
        # In-memory stores for MVP (simulating DynamoDB + Secrets Manager)
        app.state.credential_store = {}   # credential_id -> encrypted payload
        app.state.credential_metadata = {}  # credential_id -> metadata dict

        logger.info("Credential Service started on port %d", settings.service_port)
    except Exception:
        logger.exception("Failed to initialize Credential Service connections")
        raise

    yield

    # Shutdown
    await redis_client.aclose()
    await engine.dispose()
    logger.info("Credential Service stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Credential & Resource Service", version="1.0.0", lifespan=lifespan
    )
    setup_app_middleware(app)

    from app.routers import (
        bedrock, credentials, health, mcp_servers, resources, runtime_roles, skill_catalog,
    )

    app.include_router(health.router)
    # runtime_roles must register BEFORE credentials — its prefix is
    # /credentials/roles, which would otherwise be shadowed by the
    # credentials `/{credential_id}` path.
    app.include_router(runtime_roles.router, prefix="/api/v1")
    app.include_router(credentials.router, prefix="/api/v1")
    app.include_router(resources.router, prefix="/api/v1")
    app.include_router(bedrock.router, prefix="/api/v1")
    app.include_router(mcp_servers.router, prefix="/api/v1")
    app.include_router(skill_catalog.router, prefix="/api/v1")

    return app


app = create_app()
