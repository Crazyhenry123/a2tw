"""System Generator Service -- FastAPI application."""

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
            settings.pg_dsn, pool_size=5, max_overflow=10
        )
        session_factory = async_sessionmaker(
            bind=engine, class_=AsyncSession, expire_on_commit=False
        )
        redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)

        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.redis = redis_client

        # Phase 5.2b: launch the package-repair worker as an asyncio
        # task sharing this event loop. One worker per pod consumes
        # from ``a2tw:repair_jobs:queue``. Stop it on shutdown via
        # the event; ``asyncio.create_task`` doesn't block startup.
        from app.services.expert_engine.worker import run_worker
        worker_stop_event = asyncio.Event()
        worker_task = asyncio.create_task(
            run_worker(
                redis_client=redis_client,
                session_factory=session_factory,
                stop_event=worker_stop_event,
            ),
            name="package-repair-worker",
        )
        app.state.repair_worker_task = worker_task
        app.state.repair_worker_stop = worker_stop_event

        logger.info(
            "System Generator Service started on port %d", settings.service_port
        )
    except Exception:
        logger.exception(
            "Failed to initialize System Generator Service connections"
        )
        raise

    yield

    # Shutdown — signal worker first, wait for clean exit, then close
    # connections so the worker has a live Redis/DB while winding down.
    worker_stop_event.set()
    try:
        await asyncio.wait_for(worker_task, timeout=10.0)
    except asyncio.TimeoutError:
        logger.warning("Package-repair worker did not stop in 10s — cancelling")
        worker_task.cancel()
        try:
            await worker_task
        except (asyncio.CancelledError, Exception):
            pass
    await redis_client.aclose()
    await engine.dispose()
    logger.info("System Generator Service stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title="System Generator Service", version="1.0.0", lifespan=lifespan
    )
    setup_app_middleware(app)

    from app.routers import health, sessions, proposals, memory, tool_coder

    app.include_router(health.router)
    app.include_router(sessions.router, prefix="/api/v1")
    app.include_router(proposals.router, prefix="/api/v1")
    app.include_router(memory.router, prefix="/api/v1")
    app.include_router(tool_coder.router, prefix="/api/v1")

    return app


app = create_app()
