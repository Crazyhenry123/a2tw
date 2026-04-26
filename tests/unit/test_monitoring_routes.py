"""Monitoring route tests.

Uses FastAPI dependency overrides to bypass auth + DB, and monkeypatches
the CloudWatch/AgentCore clients so tests never hit AWS.
"""

from __future__ import annotations

import os
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

_SVC = os.path.join(
    os.path.dirname(__file__), "..", "..", "services", "observability"
)
if _SVC not in sys.path:
    sys.path.insert(0, _SVC)


def _make_dep(user_id="user-1", runtime_id="rt-abc123"):
    from app.services.deployment_lookup import DeploymentRef

    return DeploymentRef(
        id="dep-1",
        user_id=user_id,
        workspace_id="ws-1",
        status="deployed",
        agentcore_resources={
            "runtime_id": runtime_id,
            "runtime_arn": f"arn:aws:bedrock-agentcore:us-east-1:000:runtime/{runtime_id}",
            "endpoint_id": "ep-abc",
            "endpoint_arn": f"arn:aws:bedrock-agentcore:us-east-1:000:runtime/{runtime_id}/endpoint/ep-abc",
        } if runtime_id else {},
    )


@pytest.fixture
def app(monkeypatch):
    from app.dependencies import get_current_user, get_session
    from app.routers.monitoring import router
    from app.services import deployment_lookup

    a = FastAPI()
    a.include_router(router, prefix="/api/v1")

    user = {"id": "user-1", "role_level": 2}

    async def _user():
        return user

    async def _session():
        yield object()

    a.dependency_overrides[get_current_user] = _user
    a.dependency_overrides[get_session] = _session

    # Storage so individual tests can swap the deployment without rebuilding app.
    state = {"dep": _make_dep()}

    async def _get_deployment(session, deployment_id):
        if deployment_id == state["dep"].id:
            return state["dep"]
        return None

    async def _list_deployments(session, user_id, role_level, limit=100):
        return [state["dep"]] if state["dep"] else []

    monkeypatch.setattr(deployment_lookup, "get_deployment", _get_deployment)
    monkeypatch.setattr(deployment_lookup, "list_user_deployments", _list_deployments)

    return a, state, user


class TestListDeployments:
    def test_lists_caller_deployments(self, app):
        a, state, _user = app
        client = TestClient(a)
        resp = client.get("/api/v1/monitoring/deployments")
        assert resp.status_code == 200
        body = resp.json()
        assert body[0]["id"] == "dep-1"
        assert body[0]["runtime_id"] == "rt-abc123"
        assert body[0]["has_runtime"] is True


class TestMetricsRoute:
    def test_returns_unavailable_without_runtime(self, app):
        a, state, _ = app
        state["dep"] = _make_dep(runtime_id=None)
        client = TestClient(a)
        resp = client.get("/api/v1/monitoring/dep-1/metrics")
        assert resp.status_code == 200
        assert resp.json()["available"] is False

    def test_calls_collector_when_runtime_present(self, app, monkeypatch):
        a, _state, _ = app
        calls = {}

        async def _collect(
            self, runtime_name, endpoint_name="DEFAULT",
            period_minutes=60, gateway_arn=None,
        ):
            calls["runtime"] = runtime_name
            calls["endpoint"] = endpoint_name
            calls["period"] = period_minutes
            calls["gateway_arn"] = gateway_arn
            return {
                "collected_at": "2026-04-24T00:00:00Z",
                "runtime": {"invocations": {"values": [1], "timestamps": ["t"], "latest": 1, "total": 1}},
                "gateway": {},
                "health_score": {"score": 95, "status": "healthy"},
                "ever_invoked": True,
            }

        monkeypatch.setattr(
            "app.services.agentcore_metrics.AgentCoreMetricsCollector.__init__",
            lambda self, region="us-east-1": None,
        )
        monkeypatch.setattr(
            "app.services.agentcore_metrics.AgentCoreMetricsCollector.collect", _collect
        )

        client = TestClient(a)
        resp = client.get("/api/v1/monitoring/dep-1/metrics?period_minutes=15")
        assert resp.status_code == 200
        body = resp.json()
        assert body["available"] is True
        assert body["runtime_id"] == "rt-abc123"
        assert body["health_score"]["score"] == 95
        assert body["ever_invoked"] is True
        # runtime_name comes from DeploymentRef.runtime_name — same as runtime_id
        # in our fixture. endpoint_name falls back from endpoint_id dict value.
        assert calls["runtime"] == "rt-abc123"
        assert calls["endpoint"] == "ep-abc"
        assert calls["period"] == 15

    def test_404_on_missing(self, app):
        a, _state, _ = app
        client = TestClient(a)
        resp = client.get("/api/v1/monitoring/does-not-exist/metrics")
        assert resp.status_code == 404


class TestOwnership:
    def test_non_owner_blocked(self, app):
        a, state, user = app
        user["id"] = "somebody-else"
        user["role_level"] = 2
        client = TestClient(a)
        resp = client.get("/api/v1/monitoring/dep-1/metrics")
        assert resp.status_code == 403

    def test_admin_passes(self, app, monkeypatch):
        a, _state, user = app
        user["id"] = "somebody-else"
        user["role_level"] = 0

        async def _collect(
            self, runtime_name, endpoint_name="DEFAULT",
            period_minutes=60, gateway_arn=None,
        ):
            return {
                "collected_at": "t",
                "runtime": {},
                "gateway": {},
                "health_score": {"score": 50, "status": "degraded"},
                "ever_invoked": False,
            }

        monkeypatch.setattr(
            "app.services.agentcore_metrics.AgentCoreMetricsCollector.__init__",
            lambda self, region="us-east-1": None,
        )
        monkeypatch.setattr(
            "app.services.agentcore_metrics.AgentCoreMetricsCollector.collect", _collect
        )

        client = TestClient(a)
        resp = client.get("/api/v1/monitoring/dep-1/metrics")
        assert resp.status_code == 200


class TestLogsRoute:
    def test_returns_empty_when_log_group_missing(self, app, monkeypatch):
        a, _state, _ = app

        async def _tail(self, runtime_name, endpoint_name="DEFAULT", since_minutes=60, limit=100, filter_pattern=None, next_token=None):
            return {"events": [], "next_token": None}

        monkeypatch.setattr(
            "app.services.agentcore_logs.AgentCoreLogsClient.__init__",
            lambda self, region="us-east-1": None,
        )
        monkeypatch.setattr(
            "app.services.agentcore_logs.AgentCoreLogsClient.tail_events", _tail
        )

        client = TestClient(a)
        resp = client.get("/api/v1/monitoring/dep-1/logs?limit=10")
        assert resp.status_code == 200
        body = resp.json()
        assert body["events"] == []
        assert body["runtime_id"] == "rt-abc123"

    def test_filter_pattern_length_capped(self, app, monkeypatch):
        """filter_pattern > 256 chars → 422 validation error, no boto call.

        Protects the shared CloudWatch rate limit for the task.
        """
        a, _state, _ = app
        called = {"count": 0}

        async def _tail(self, runtime_name, endpoint_name="DEFAULT", since_minutes=60, limit=100, filter_pattern=None, next_token=None):
            called["count"] += 1
            return {"events": [], "next_token": None}

        monkeypatch.setattr(
            "app.services.agentcore_logs.AgentCoreLogsClient.__init__",
            lambda self, region="us-east-1": None,
        )
        monkeypatch.setattr(
            "app.services.agentcore_logs.AgentCoreLogsClient.tail_events", _tail
        )

        client = TestClient(a)
        resp = client.get(
            "/api/v1/monitoring/dep-1/logs",
            params={"filter_pattern": "x" * 300},
        )
        assert resp.status_code == 422
        assert called["count"] == 0

    def test_passes_filter_pattern(self, app, monkeypatch):
        a, _state, _ = app
        captured = {}

        async def _tail(self, runtime_name, endpoint_name="DEFAULT", since_minutes=60, limit=100, filter_pattern=None, next_token=None):
            captured.update(
                runtime_name=runtime_name, filter_pattern=filter_pattern, limit=limit
            )
            return {
                "events": [
                    {
                        "timestamp": "2026-04-24T00:00:00Z",
                        "ingested_at": "2026-04-24T00:00:00Z",
                        "message": "ERROR something",
                        "stream": "session-1",
                        "event_id": "e1",
                    }
                ],
                "next_token": "tok",
            }

        monkeypatch.setattr(
            "app.services.agentcore_logs.AgentCoreLogsClient.__init__",
            lambda self, region="us-east-1": None,
        )
        monkeypatch.setattr(
            "app.services.agentcore_logs.AgentCoreLogsClient.tail_events", _tail
        )

        client = TestClient(a)
        resp = client.get(
            "/api/v1/monitoring/dep-1/logs?filter_pattern=ERROR&limit=5"
        )
        assert resp.status_code == 200
        assert captured["filter_pattern"] == "ERROR"
        assert captured["limit"] == 5
        assert resp.json()["next_token"] == "tok"


class TestRuntimeStatus:
    def test_not_deployed_when_no_runtime(self, app):
        a, state, _ = app
        state["dep"] = _make_dep(runtime_id=None)
        client = TestClient(a)
        resp = client.get("/api/v1/monitoring/dep-1/runtime-status")
        assert resp.status_code == 200
        assert resp.json()["status"] == "NOT_DEPLOYED"

    def test_client_error_does_not_leak_account_id(self, app, monkeypatch):
        """AccessDenied from boto includes our role ARN + account ID.

        Route must sanitize failure_reason so users can't enumerate
        infra details. Full exception goes to server logs only.
        """
        a, _state, _ = app
        from botocore.exceptions import ClientError

        def _raising_init(self, region="us-east-1"):
            pass

        async def _get(self, runtime_id, endpoint_id=None):
            err = ClientError(
                {
                    "Error": {
                        "Code": "AccessDeniedException",
                        "Message": (
                            "User: arn:aws:sts::123456789012:assumed-role/"
                            "a2tw-dev-observability-task/abc is not authorized "
                            "on arn:aws:bedrock-agentcore:us-east-1:123456789012:"
                            "runtime/rt-leak"
                        ),
                    }
                },
                "GetAgentRuntime",
            )
            # Simulate the real _blocking_status path by calling it directly.
            from app.services.agentcore_runtime_status import (
                AgentCoreRuntimeStatusClient,
            )
            client = AgentCoreRuntimeStatusClient.__new__(AgentCoreRuntimeStatusClient)

            class _Ctrl:
                def _make_api_call(self, op, params):
                    raise err
            client._ctrl = _Ctrl()
            client._region = "us-east-1"
            return client._blocking_status(runtime_id, endpoint_id)

        monkeypatch.setattr(
            "app.services.agentcore_runtime_status.AgentCoreRuntimeStatusClient.__init__",
            _raising_init,
        )
        monkeypatch.setattr(
            "app.services.agentcore_runtime_status.AgentCoreRuntimeStatusClient.get_runtime_status",
            _get,
        )

        client = TestClient(a)
        resp = client.get("/api/v1/monitoring/dep-1/runtime-status")
        assert resp.status_code == 200
        body = resp.json()
        assert "123456789012" not in (body.get("failure_reason") or "")
        assert "arn:aws" not in (body.get("failure_reason") or "")
        assert body["status"] == "UNKNOWN"

    def test_fetches_from_control_plane(self, app, monkeypatch):
        a, _state, _ = app

        async def _get(self, runtime_id, endpoint_id=None):
            return {
                "status": "READY",
                "endpoint_status": "ACTIVE",
                "last_updated_at": "2026-04-24T01:00:00Z",
                "failure_reason": None,
                "runtime_arn": "arn:aws:...:rt-abc123",
                "runtime_version": "1",
            }

        monkeypatch.setattr(
            "app.services.agentcore_runtime_status.AgentCoreRuntimeStatusClient.__init__",
            lambda self, region="us-east-1": None,
        )
        monkeypatch.setattr(
            "app.services.agentcore_runtime_status.AgentCoreRuntimeStatusClient.get_runtime_status",
            _get,
        )

        client = TestClient(a)
        resp = client.get("/api/v1/monitoring/dep-1/runtime-status")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "READY"
        assert body["endpoint_status"] == "ACTIVE"
        assert body["runtime_version"] == "1"
