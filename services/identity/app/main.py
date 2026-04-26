"""Identity & Access Service -- FastAPI application."""

import asyncio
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
            settings.pg_dsn, pool_size=10, max_overflow=20
        )
        session_factory = async_sessionmaker(
            bind=engine, class_=AsyncSession, expire_on_commit=False
        )
        redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)

        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.redis = redis_client

        # Start background suspension reactivation task
        from app.services.suspension_reactivator import run_reactivation_loop
        reactivation_task = asyncio.create_task(
            run_reactivation_loop(session_factory, interval=30)
        )

        logger.info("Identity Service started on port %d", settings.service_port)
    except Exception:
        logger.exception("Failed to initialize Identity Service connections")
        raise

    yield
    reactivation_task.cancel()

    # Shutdown
    await redis_client.aclose()
    await engine.dispose()
    logger.info("Identity Service stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Identity & Access Service",
        version="1.0.0",
        lifespan=lifespan,
    )
    setup_app_middleware(app)

    from app.routers import (
        admin_departments,
        admin_quotas,
        admin_roles,
        admin_users,
        auth,
        dept_admin,
        health,
        internal,
        profile,
        user_resources,
    )

    app.include_router(health.router)
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(profile.router, prefix="/api/v1")
    app.include_router(admin_users.router, prefix="/api/v1")
    app.include_router(admin_roles.router, prefix="/api/v1")
    app.include_router(admin_quotas.router, prefix="/api/v1")
    app.include_router(admin_departments.router, prefix="/api/v1")
    app.include_router(dept_admin.router, prefix="/api/v1")
    app.include_router(user_resources.router, prefix="/api/v1")
    app.include_router(internal.router, prefix="/api/v1")

    return app


app = create_app()
