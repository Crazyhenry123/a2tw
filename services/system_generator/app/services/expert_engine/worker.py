"""Redis-backed worker that runs package_repair jobs.

Lives in system_generator because that's where the expert-agent
personas live. Reads from the Redis list the deployment service
LPUSHes to, pulls the ``repair_jobs`` row from Postgres (the
deployment service owns the table), runs the repair persona, writes
progress + outcome back to the same row.

Startup: ``main.py`` launches this as an ``asyncio.create_task`` so
it shares the FastAPI event loop, app.state.redis, and the session
factory. One worker per pod — scale horizontally by scaling the
system-generator ECS service if throughput ever exceeds one repair
at a time (unlikely at dev volume).

Failure behavior:
  - Redis transient error → log + backoff 5s → retry
  - Package-repair raised exception → mark job ``failed`` with the
    exception type as the stopped_reason, keep serving
  - Worker crash → row stays ``running`` until an ops reaper
    (Phase 5.4) times it out. For 5.2b, operators just restart the
    task; any stale ``running`` row is manually cleaned.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text

from app.services.expert_engine.personas import package_repair

logger = logging.getLogger(__name__)


_REPAIR_QUEUE_KEY = "a2tw:repair_jobs:queue"
_BRPOP_TIMEOUT_S = 5          # seconds; BRPOP blocks this long before looping
_REDIS_BACKOFF_S = 5
_SHUTDOWN_POLL_S = 0.2         # how often we check the stop event between blocks


async def run_worker(
    *,
    redis_client: Any,
    session_factory: Any,
    stop_event: asyncio.Event,
) -> None:
    """Main worker loop.

    Exits cleanly when ``stop_event`` is set (FastAPI lifespan
    shutdown). Never raises — logs and continues. Callers must await
    the coroutine; ``asyncio.create_task`` it in lifespan startup.
    """
    logger.info("Package-repair worker loop starting")
    while not stop_event.is_set():
        try:
            # BRPOP blocks until a message arrives or the timeout
            # fires. On timeout we loop; that gives the stop_event a
            # chance to preempt us.
            popped = await redis_client.brpop(
                _REPAIR_QUEUE_KEY, timeout=_BRPOP_TIMEOUT_S,
            )
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception(
                "Redis BRPOP failed; sleeping %ss before retry",
                _REDIS_BACKOFF_S,
            )
            try:
                await asyncio.wait_for(
                    stop_event.wait(), timeout=_REDIS_BACKOFF_S,
                )
            except asyncio.TimeoutError:
                pass
            continue

        if popped is None:
            continue  # timeout, no message
        # redis-py returns (key, value) with decode_responses=True
        _queue_key, repair_job_id = popped
        try:
            await _process_one_job(
                repair_job_id=repair_job_id,
                session_factory=session_factory,
            )
        except Exception:
            logger.exception(
                "Worker raised on repair_job_id=%s; continuing loop",
                repair_job_id,
            )

    logger.info("Package-repair worker loop stopping")


async def _process_one_job(
    *, repair_job_id: str, session_factory: Any,
) -> None:
    """Load the job row, run the persona, persist the result."""
    async with session_factory() as session:
        row = await _load_job(session, repair_job_id)
        if row is None:
            logger.warning(
                "repair_job_id=%s not found in DB; skipping", repair_job_id,
            )
            return
        # Only run if still queued — if someone manually flipped the
        # status or an earlier worker already started, don't trample.
        if row["status"] != "queued":
            logger.info(
                "repair_job_id=%s has status=%s, not queued; skipping",
                repair_job_id, row["status"],
            )
            return

        await session.execute(text(
            "UPDATE deployments.repair_jobs "
            "   SET status = 'running', started_at = :now, "
            "       progress = CAST(:p AS jsonb) "
            " WHERE id = :jid"
        ), {
            "jid": repair_job_id,
            "now": datetime.now(timezone.utc),
            "p": json.dumps({"step": "started"}),
        })
        await session.commit()

    # Capture what we'll need from the row so we can release the
    # initial session before the long-running persona call.
    package_id = str(row["package_id"])
    proposal_id = str(row["proposal_id"])
    workspace_id = str(row["workspace_id"])
    user_id = str(row["user_id"])

    # Progress callback: writes the latest step into the row's
    # ``progress`` JSONB. Opens a short-lived session per call —
    # deliberate, so we don't hold a transaction across the agent's
    # (possibly slow) tool calls.
    def _make_progress_cb():
        latest_step: dict = {}

        def _cb(step: str, details: dict) -> None:
            latest_step.clear()
            latest_step.update({"step": step, **details})
            # Fire-and-forget task; don't block the persona loop on
            # DB latency. Errors here are logged but never halt
            # the repair.
            asyncio.create_task(_write_progress(
                session_factory, repair_job_id, dict(latest_step),
            ))
        return _cb

    try:
        # Open a session dedicated to the repair — the persona's
        # DB tools (patch_proposal) reuse it.
        async with session_factory() as persona_session:
            outcome = await package_repair.run(
                package_id=package_id,
                proposal_id=proposal_id,
                workspace_id=workspace_id,
                user_id=user_id,
                # System-to-service auth for HTTP callbacks into the
                # deployment service. Dev uses header-based auth; prod
                # will swap this for a service JWT. Phase 5.2b ships
                # the dev path; JWT is a 5.4 concern.
                auth_headers={"X-Dev-User-Id": user_id},
                db_session=persona_session,
                on_progress=_make_progress_cb(),
            )
        final_status = "succeeded" if outcome.success else "failed"
        outcome_payload = outcome.to_dict()
    except Exception as e:
        logger.exception("Repair persona crashed for job_id=%s", repair_job_id)
        final_status = "failed"
        outcome_payload = {
            "success": False,
            "stopped_reason": f"worker error: {e.__class__.__name__}",
            "iterations": 0,
            "patches": [],
            "final_findings": [],
            "ci_runs": [],
            "budget_spent": {},
            "escalations": [],
            "transcript": [],
        }

    async with session_factory() as session:
        await session.execute(text(
            "UPDATE deployments.repair_jobs "
            "   SET status = :status, finished_at = :now, "
            "       outcome = CAST(:outcome AS jsonb) "
            " WHERE id = :jid"
        ), {
            "jid": repair_job_id,
            "status": final_status,
            "now": datetime.now(timezone.utc),
            "outcome": json.dumps(outcome_payload),
        })
        await session.commit()


async def _load_job(session, repair_job_id: str) -> dict | None:
    result = await session.execute(text(
        "SELECT id, package_id, proposal_id, workspace_id, user_id, status "
        "  FROM deployments.repair_jobs WHERE id = :jid"
    ), {"jid": repair_job_id})
    row = result.mappings().first()
    return dict(row) if row else None


async def _write_progress(
    session_factory: Any, repair_job_id: str, progress: dict,
) -> None:
    try:
        async with session_factory() as session:
            await session.execute(text(
                "UPDATE deployments.repair_jobs "
                "   SET progress = CAST(:p AS jsonb) "
                " WHERE id = :jid"
            ), {"jid": repair_job_id, "p": json.dumps(progress)})
            await session.commit()
    except Exception:
        logger.exception(
            "Progress write failed for repair_job_id=%s; persona loop "
            "continues (progress is non-critical)",
            repair_job_id,
        )
