"""Core Domain Service -- Agents, Skills, MOBs, Workspaces."""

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

        from a2tw_common.clients.identity_client import IdentityClient

        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.redis = redis_client
        app.state.identity_client = IdentityClient(base_url=settings.identity_service_url)

        logger.info("Core Domain Service started on port %d", settings.service_port)
    except Exception:
        logger.exception("Failed to initialize Core Domain Service connections")
        raise

    yield

    # Shutdown
    await redis_client.aclose()
    await engine.dispose()
    logger.info("Core Domain Service stopped")


def create_app() -> FastAPI:
    app = FastAPI(title="Core Domain Service", version="1.0.0", lifespan=lifespan)
    setup_app_middleware(app)

    from app.routers import (
        health, agents, agent_templates, skills, mobs, workspaces,
        data_sources, tools, dept_tools, admin_approvals, kb_build,
    )

    app.include_router(health.router)
    app.include_router(agent_templates.router, prefix="/api/v1")
    app.include_router(agents.router, prefix="/api/v1")
    app.include_router(skills.router, prefix="/api/v1")
    app.include_router(tools.router, prefix="/api/v1")
    app.include_router(mobs.router, prefix="/api/v1")
    app.include_router(workspaces.router, prefix="/api/v1")
    app.include_router(data_sources.router, prefix="/api/v1")
    app.include_router(dept_tools.router, prefix="/api/v1")
    app.include_router(admin_approvals.router, prefix="/api/v1")
    app.include_router(kb_build.router, prefix="/api/v1")

    return app


app = create_app()
