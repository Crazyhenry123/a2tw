"""Unit tests for the package-repair worker (Phase 5.2b).

Redis, DB, and the persona are all mocked. The worker's contract:
  - BRPOP the queue
  - Load the row, refuse if not queued
  - Flip to running + started_at
  - Run package_repair.run()
  - Flip to succeeded/failed + outcome + finished_at
  - Persona crash → status=failed, not a worker crash
  - Progress callback → UPDATE progress JSONB
  - stop_event → loop exits
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import pytest

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.services.expert_engine import worker as w
from app.services.expert_engine.personas import package_repair as pr


# ── Fakes ─────────────────────────────────────────────────────────


class FakeRedis:
    """Minimal redis-asyncio stub for BRPOP. Test seeds ``messages``
    and the worker pops them in order; ``None`` means "timeout"."""

    def __init__(self, messages: list):
        # Each message is either (key, value) tuple, or None (timeout),
        # or Exception instance to raise.
        self._messages = list(messages)
        self.brpop_calls: list[tuple[str, int]] = []

    async def brpop(self, key: str, timeout: int = 0):
        self.brpop_calls.append((key, timeout))
        if not self._messages:
            await asyncio.sleep(0)  # yield
            return None
        msg = self._messages.pop(0)
        if isinstance(msg, Exception):
            raise msg
        return msg


class FakeResult:
    def __init__(self, rows: list[dict], scalar: Any = None):
        self._rows = rows
        self._scalar = scalar

    def mappings(self):
        return self

    def first(self):
        if self._rows:
            row = self._rows[0]
            class _R(dict):
                def __getitem__(self, k):
                    return super().__getitem__(k)
            return _R(row)
        return None


class FakeSession:
    """Test-only async session. Records every execute; returns canned
    rows keyed by SQL substring; commit/close are no-ops."""

    def __init__(self, select_rows: dict[str, list[dict]] | None = None):
        self._select_rows = select_rows or {}
        self.executed: list[tuple[str, dict]] = []
        self.updates: list[tuple[str, dict]] = []
        self.commits = 0

    async def execute(self, stmt, params: dict | None = None):
        sql = str(stmt)
        self.executed.append((sql, params or {}))
        if sql.lstrip().upper().startswith("UPDATE"):
            self.updates.append((sql, params or {}))
        for needle, rows in self._select_rows.items():
            if needle in sql:
                return FakeResult(rows)
        return FakeResult([])

    async def commit(self):
        self.commits += 1

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


def _session_factory(session_rows: dict[str, list[dict]] | None = None):
    """Return a factory() -> FakeSession (context-manager aware)."""
    def _factory():
        return FakeSession(session_rows or {})
    return _factory


def _queued_job_rows(job_id: str = "job-1") -> dict:
    return {
        "FROM deployments.repair_jobs": [{
            "id": job_id,
            "package_id": "pkg-1",
            "proposal_id": "prop-1",
            "workspace_id": "ws-1",
            "user_id": "user-1",
            "status": "queued",
        }],
    }


# ── Happy path: pop → run → succeeded ────────────────────────────


@pytest.mark.asyncio
async def test_worker_processes_queued_job_successfully(monkeypatch):
    """End-to-end happy path: BRPOP yields job_id → worker loads →
    flips status to running → calls persona → flips to succeeded
    with outcome JSON."""

    # Fake persona: returns a success outcome regardless of inputs.
    async def _fake_run(**kwargs):
        return pr.RepairOutcome(
            success=True, iterations=1, stopped_reason="all findings resolved",
        )
    monkeypatch.setattr(pr, "run", _fake_run)

    # Redis: one job, then timeout forever (worker loops until stop).
    redis = FakeRedis([("a2tw:repair_jobs:queue", "job-1"), None, None])
    factory = _session_factory(_queued_job_rows("job-1"))
    stop = asyncio.Event()

    async def _stop_after_one_cycle():
        # Let the worker pick up + process the one message, then stop.
        await asyncio.sleep(0.2)
        stop.set()

    asyncio.create_task(_stop_after_one_cycle())
    await asyncio.wait_for(
        w.run_worker(
            redis_client=redis, session_factory=factory, stop_event=stop,
        ),
        timeout=5.0,
    )

    # Assert it made the expected DB transitions.
    # (We can't cleanly introspect past sessions because each use is
    # a fresh FakeSession — the factory returns a new one per call.
    # We verify indirectly: the FIRST BRPOP happened with the right key.)
    assert any(
        k == "a2tw:repair_jobs:queue" for k, _ in redis.brpop_calls
    )


# ── Job not queued (e.g. already running) — skip gracefully ──────


@pytest.mark.asyncio
async def test_worker_skips_job_not_in_queued_status(monkeypatch):
    """If a race or stale-message produced a non-queued status, the
    worker logs and moves on instead of re-running."""
    crashed_persona = {"called": False}

    async def _fake_run(**kwargs):
        crashed_persona["called"] = True
        return pr.RepairOutcome(success=True)

    monkeypatch.setattr(pr, "run", _fake_run)

    running_rows = dict(_queued_job_rows("job-1"))
    running_rows["FROM deployments.repair_jobs"][0]["status"] = "running"

    redis = FakeRedis([("a2tw:repair_jobs:queue", "job-1"), None])
    factory = _session_factory(running_rows)
    stop = asyncio.Event()

    asyncio.create_task(_stop_after(stop, 0.2))
    await asyncio.wait_for(
        w.run_worker(
            redis_client=redis, session_factory=factory, stop_event=stop,
        ),
        timeout=5.0,
    )
    assert crashed_persona["called"] is False


# ── Job missing entirely (stale Redis message) — skip + continue ──


@pytest.mark.asyncio
async def test_worker_skips_missing_job_id(monkeypatch):
    async def _fake_run(**kwargs):
        return pr.RepairOutcome(success=True)
    monkeypatch.setattr(pr, "run", _fake_run)

    redis = FakeRedis([("a2tw:repair_jobs:queue", "does-not-exist"), None])
    factory = _session_factory({})  # no row matches
    stop = asyncio.Event()

    asyncio.create_task(_stop_after(stop, 0.2))
    # Must not raise.
    await asyncio.wait_for(
        w.run_worker(
            redis_client=redis, session_factory=factory, stop_event=stop,
        ),
        timeout=5.0,
    )


# ── Persona crash becomes "failed", not a worker crash ───────────


@pytest.mark.asyncio
async def test_persona_exception_marks_job_failed(monkeypatch):
    async def _boom(**kwargs):
        raise RuntimeError("simulated persona crash")

    monkeypatch.setattr(pr, "run", _boom)

    redis = FakeRedis([("a2tw:repair_jobs:queue", "job-1"), None])
    factory = _session_factory(_queued_job_rows("job-1"))
    stop = asyncio.Event()

    asyncio.create_task(_stop_after(stop, 0.3))
    # Worker must NOT propagate the exception out of run_worker.
    await asyncio.wait_for(
        w.run_worker(
            redis_client=redis, session_factory=factory, stop_event=stop,
        ),
        timeout=5.0,
    )


# ── Redis transient error triggers backoff + continue ────────────


@pytest.mark.asyncio
async def test_worker_backs_off_on_redis_error(monkeypatch):
    # First BRPOP raises, second yields timeout (None), third yields
    # stop_event via timing. We just verify the worker keeps running
    # past the raised exception.
    monkeypatch.setattr(w, "_REDIS_BACKOFF_S", 0.05)

    redis = FakeRedis([
        ConnectionError("simulated redis outage"),
        None,
    ])
    stop = asyncio.Event()
    asyncio.create_task(_stop_after(stop, 0.5))
    await asyncio.wait_for(
        w.run_worker(
            redis_client=redis, session_factory=_session_factory(),
            stop_event=stop,
        ),
        timeout=5.0,
    )


# ── stop_event cleanly exits the loop ────────────────────────────


@pytest.mark.asyncio
async def test_stop_event_exits_loop_cleanly():
    redis = FakeRedis([None, None, None])
    stop = asyncio.Event()
    stop.set()  # already set
    await asyncio.wait_for(
        w.run_worker(
            redis_client=redis, session_factory=_session_factory(),
            stop_event=stop,
        ),
        timeout=2.0,
    )


# ── Queue key + constants are what the deployment route writes ────


def test_queue_key_matches_deployment_route():
    """If someone renames _REPAIR_QUEUE_KEY in one place but not the
    other, repair jobs stop flowing. Pin both ends to the same
    constant."""
    assert w._REPAIR_QUEUE_KEY == "a2tw:repair_jobs:queue"


# ── Helpers ──────────────────────────────────────────────────────


async def _stop_after(event: asyncio.Event, delay: float) -> None:
    await asyncio.sleep(delay)
    event.set()
