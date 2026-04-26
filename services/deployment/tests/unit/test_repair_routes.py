"""Unit tests for the repair-job routes (Phase 5.2b).

  POST /api/v1/packages/{pkg_id}/repair        — enqueue
  GET  /api/v1/packages/{pkg_id}/repair/{job_id} — poll

Fake DB + fake Redis. No real FastAPI Request — we call the route
handlers directly because the deployment service has no TestClient
harness yet (adding one is scope creep). All the dependency objects
pass through clearly.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

SERVICE_ROOT = Path(__file__).resolve().parents[2]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

# a2tw_common is a sibling package used by the router for permissions.
# In prod it's pip-installed into the container; in local tests we
# point sys.path at the source tree.
_REPO_ROOT = Path(__file__).resolve().parents[4]
_A2TW_COMMON = _REPO_ROOT / "packages" / "a2tw_common"
if _A2TW_COMMON.exists() and str(_A2TW_COMMON) not in sys.path:
    sys.path.insert(0, str(_A2TW_COMMON))

from app.routers import packages as routes


# ── Fakes ─────────────────────────────────────────────────────────


class FakeResult:
    def __init__(self, rows=None, scalar=None):
        self._rows = rows or []
        self._scalar = scalar

    def mappings(self):
        return self

    def first(self):
        return _row(self._rows[0]) if self._rows else None

    def scalar_one(self):
        return self._scalar


def _row(d: dict) -> dict:
    """Dict that behaves like a Row mapping."""
    class _R(dict):
        def __getitem__(self, k):
            return super().__getitem__(k)
    return _R(d)


class FakeSession:
    """Routes canned responses by SQL substring match."""

    def __init__(
        self,
        *,
        package_row: dict | None = None,
        existing_job_row: dict | None = None,
        insert_returning_id: str | None = None,
        job_row: dict | None = None,
    ):
        self._package_row = package_row
        self._existing_job_row = existing_job_row
        self._insert_returning_id = insert_returning_id
        self._job_row = job_row
        self.executed: list[tuple[str, dict]] = []
        self.commits = 0

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        self.executed.append((sql, params or {}))

        if "FROM deployments.deployment_packages" in sql:
            return FakeResult(
                rows=[self._package_row] if self._package_row else []
            )
        if "FROM deployments.repair_jobs" in sql and "package_id = :pkg" in sql and "status IN" in sql:
            # in-flight-check query
            return FakeResult(
                rows=[self._existing_job_row] if self._existing_job_row else []
            )
        if "FROM deployments.repair_jobs" in sql and "WHERE id =" in sql:
            # GET by id
            return FakeResult(rows=[self._job_row] if self._job_row else [])
        if "INSERT INTO deployments.repair_jobs" in sql:
            return FakeResult(scalar=self._insert_returning_id)
        return FakeResult()

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        pass


class FakeRedis:
    def __init__(self, fail: bool = False):
        self.pushed: list[tuple[str, str]] = []
        self._fail = fail

    async def lpush(self, key: str, value: str):
        if self._fail:
            raise ConnectionError("simulated redis down")
        self.pushed.append((key, value))


def _fake_request(redis):
    # FastAPI Request has app.state.redis; we only need that attribute.
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(redis=redis)))


def _user() -> dict:
    return {"id": "user-1", "department": "Engineering", "role_level": 2}


_PACKAGE_ROW = {
    "pkg_id": "pkg-abc",
    "workspace_id": "ws-1",
    "proposal_id": "prop-1",
    "s3_prefix": "s3://x/packages/pkg-abc/",
    "content_hash": "sha256:deadbeef",
    "manifest": {
        "files": [],
        "skill_authorization_errors": [
            {"skill_ref": "pdf", "reason": "not_uuid",
             "hint": "...", "agent_name": "writer"},
        ],
        "validation_errors": [],
    },
    "status": "built",
    "built_at": None,
    "signed_at": None,
    "signed_by": None,
    "deployment_id": None,
}


# Bypass the `_ensure_workspace_access` DB call — we're testing the
# router logic, not the ownership check which has its own test path.


@pytest.fixture(autouse=True)
def _stub_ownership_check(monkeypatch):
    async def _noop(*args, **kwargs):
        return None
    monkeypatch.setattr(routes, "_ensure_workspace_access", _noop)


@pytest.fixture(autouse=True)
def _stub_permission_check(monkeypatch):
    monkeypatch.setattr(
        routes, "require_write_permission", lambda *a, **kw: None,
    )


# ── POST /repair — happy path ─────────────────────────────────────


@pytest.mark.asyncio
async def test_enqueue_repair_job_happy_path():
    session = FakeSession(
        package_row=_PACKAGE_ROW,
        existing_job_row=None,
        insert_returning_id="job-new-1",
    )
    redis = FakeRedis()
    request = _fake_request(redis)

    resp = await routes.enqueue_repair_job(
        pkg_id="pkg-abc", request=request, session=session, user=_user(),
    )

    assert resp == {"repair_job_id": "job-new-1", "status": "queued"}
    assert redis.pushed == [("a2tw:repair_jobs:queue", "job-new-1")]
    assert session.commits == 1


# ── POST /repair — no findings → 409 ──────────────────────────────


@pytest.mark.asyncio
async def test_enqueue_refuses_when_package_has_no_findings():
    clean_pkg = dict(_PACKAGE_ROW)
    clean_pkg["manifest"] = {"files": []}  # no findings keys at all
    session = FakeSession(package_row=clean_pkg)
    request = _fake_request(FakeRedis())

    with pytest.raises(HTTPException) as exc:
        await routes.enqueue_repair_job(
            pkg_id="pkg-abc", request=request, session=session, user=_user(),
        )
    assert exc.value.status_code == 409
    assert "no findings" in exc.value.detail.lower()


# ── POST /repair — existing in-flight job → 409 ──────────────────


@pytest.mark.asyncio
async def test_enqueue_refuses_when_repair_already_in_flight():
    session = FakeSession(
        package_row=_PACKAGE_ROW,
        existing_job_row={"id": "job-existing-1"},
    )
    request = _fake_request(FakeRedis())

    with pytest.raises(HTTPException) as exc:
        await routes.enqueue_repair_job(
            pkg_id="pkg-abc", request=request, session=session, user=_user(),
        )
    assert exc.value.status_code == 409
    assert "already in flight" in exc.value.detail.lower()


# ── POST /repair — Redis LPUSH fails → still creates row ─────────


@pytest.mark.asyncio
async def test_enqueue_tolerates_redis_failure(caplog):
    """The DB INSERT already committed; returning an error would
    leak a stale row. Log + return 202 anyway so the caller sees
    the job_id and a reaper (Phase 5.4) can re-enqueue."""
    session = FakeSession(
        package_row=_PACKAGE_ROW,
        insert_returning_id="job-new-1",
    )
    redis = FakeRedis(fail=True)
    request = _fake_request(redis)

    resp = await routes.enqueue_repair_job(
        pkg_id="pkg-abc", request=request, session=session, user=_user(),
    )
    assert resp["repair_job_id"] == "job-new-1"
    assert any(
        "Redis LPUSH failed" in r.message for r in caplog.records
    )


# ── GET /repair/{id} — happy path ────────────────────────────────


@pytest.mark.asyncio
async def test_get_repair_job_happy_path():
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    session = FakeSession(
        package_row=_PACKAGE_ROW,
        job_row={
            "id": "job-1",
            "package_id": "pkg-abc",
            "proposal_id": "prop-1",
            "status": "running",
            "progress": {"step": "iteration_end", "iteration": 1},
            "outcome": None,
            "created_at": now,
            "started_at": now,
            "finished_at": None,
        },
    )
    resp = await routes.get_repair_job(
        pkg_id="pkg-abc", repair_job_id="job-1",
        session=session, user=_user(),
    )
    assert resp["id"] == "job-1"
    assert resp["status"] == "running"
    assert resp["progress"]["iteration"] == 1
    assert resp["outcome"] is None
    assert resp["finished_at"] is None


# ── GET /repair/{id} — not found → 404 ───────────────────────────


@pytest.mark.asyncio
async def test_get_repair_job_not_found():
    session = FakeSession(package_row=_PACKAGE_ROW, job_row=None)

    with pytest.raises(HTTPException) as exc:
        await routes.get_repair_job(
            pkg_id="pkg-abc", repair_job_id="job-missing",
            session=session, user=_user(),
        )
    assert exc.value.status_code == 404
