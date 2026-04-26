"""Phase 4: Audit events are captured for all state-changing operations.

Tests: create agent -> verify audit event exists with correct fields.

Run:
    python tests/rbac/test_phase4_audit_events.py

Requires: identity, core_domain, guardrail, audit_governance services running.
         Migration 001_audit_events.sql applied.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

IDENTITY = os.getenv("A2TW_IDENTITY_URL", "http://localhost:8001/api/v1")
CORE = os.getenv("A2TW_CORE_DOMAIN_URL", "http://localhost:8003/api/v1")
GUARDRAIL = os.getenv("A2TW_GUARDRAIL_URL", "http://localhost:8006/api/v1")
AUDIT = os.getenv("A2TW_AUDIT_URL", "http://localhost:8008/api/v1")
ADMIN_ID = "00000000-0000-0000-0000-000000000100"
TIMEOUT = 10


def _req(method, base, path, user_id=None, body=None):
    headers = {"Content-Type": "application/json"}
    if user_id:
        headers["X-Dev-User-Id"] = user_id
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(f"{base}{path}", data=data, headers=headers, method=method)
    try:
        resp = urllib.request.urlopen(req, timeout=TIMEOUT)
        raw = resp.read()
        return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, json.loads(raw) if raw else {}


def _login(tag):
    _, data = _req("POST", IDENTITY, "/auth/dev-login", body={
        "email": f"phase4-{tag}-{uuid.uuid4().hex[:6]}@test.com",
        "display_name": f"Phase4 {tag}",
        "department": "Engineering", "job_title": "Engineer",
    })
    return data["user_id"]


def _get_latest_audit_event(admin_id, action=None, resource_type=None):
    """Query audit events and return the latest matching one."""
    params = []
    if action:
        params.append(f"action={action}")
    if resource_type:
        params.append(f"resource_type={resource_type}")
    qs = ("?" + "&".join(params)) if params else ""
    s, data = _req("GET", AUDIT, f"/audit/events{qs}&limit=1" if qs else "/audit/events?limit=1", admin_id)
    if s != 200:
        return None
    items = data.get("items", [])
    return items[0] if items else None


results: list[tuple[str, bool, int, int]] = []


def T(name, actual, expected):
    ok = actual == expected
    results.append((name, ok, actual, expected))
    print(f"  {'PASS' if ok else 'FAIL'} {name} (got {actual}, expected {expected})")


def T_bool(name, condition):
    results.append((name, condition, 1 if condition else 0, 1))
    print(f"  {'PASS' if condition else 'FAIL'} {name}")


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

print("=== Phase 4 Setup ===")
uid_a = _login("userA")
print(f"  user_a={uid_a}")

# ---------------------------------------------------------------------------
# VERIFY MOCK DATA IS GONE
# ---------------------------------------------------------------------------

print("\n=== Mock Data Replaced ===")
s, data = _req("GET", AUDIT, "/audit/events", ADMIN_ID)
T("T4-01 GET /audit/events as admin", s, 200)
# Should not contain the old mock event IDs
if s == 200:
    ids = [e.get("id") for e in data.get("items", [])]
    T_bool("T4-02 no mock event IDs (evt-001..005)", "evt-001" not in ids)

# ---------------------------------------------------------------------------
# CREATE OPERATIONS PRODUCE EVENTS
# ---------------------------------------------------------------------------

print("\n=== Create Operations Produce Audit Events ===")

# Agent create
s, agent = _req("POST", CORE, "/agents", uid_a, {
    "name": "audit-test-agent", "role_type": "custom",
    "model_id": "anthropic.claude-sonnet-4-6-v1",
})
assert s == 201, f"agent create failed: {agent}"
agent_id = agent["id"]

evt = _get_latest_audit_event(ADMIN_ID, action="agent.create")
T_bool("T4-03 agent.create event exists", evt is not None)
if evt:
    T_bool("T4-04 event actor_id matches user", evt["actor_id"] == uid_a)
    T_bool("T4-05 event resource_id matches agent", evt["resource_id"] == agent_id)
    T_bool("T4-06 event has department", evt.get("department") == "Engineering")
else:
    T_bool("T4-04 event actor_id matches user", False)
    T_bool("T4-05 event resource_id matches agent", False)
    T_bool("T4-06 event has department", False)

# Workspace create
s, ws = _req("POST", CORE, "/workspaces", uid_a, {
    "name": "audit-test-ws", "business_scenario": "test",
})
assert s == 201
evt = _get_latest_audit_event(ADMIN_ID, action="workspace.create")
T_bool("T4-07 workspace.create event exists", evt is not None and evt["resource_type"] == "workspace")

# Guardrail create
s, gr = _req("POST", GUARDRAIL, "/guardrails", uid_a, {
    "name": "audit-test-gr", "scope_type": "input",
    "rules": {"block_pii": True}, "is_mandatory": False,
})
assert s == 201
evt = _get_latest_audit_event(ADMIN_ID, action="guardrail.create")
T_bool("T4-08 guardrail.create event exists", evt is not None and evt["resource_type"] == "guardrail")

# ---------------------------------------------------------------------------
# UPDATE + DELETE OPERATIONS
# ---------------------------------------------------------------------------

print("\n=== Update & Delete Events ===")

s, _ = _req("PATCH", CORE, f"/agents/{agent_id}", uid_a, {"name": "audit-updated"})
assert s == 200
evt = _get_latest_audit_event(ADMIN_ID, action="agent.update")
T_bool("T4-09 agent.update event exists", evt is not None and evt["resource_id"] == agent_id)

# Delete
s2, agent2 = _req("POST", CORE, "/agents", uid_a, {
    "name": "audit-delete-me", "role_type": "custom",
    "model_id": "anthropic.claude-sonnet-4-6-v1",
})
assert s2 == 201
s, _ = _req("DELETE", CORE, f"/agents/{agent2['id']}", uid_a)
assert s == 204
evt = _get_latest_audit_event(ADMIN_ID, action="agent.delete")
T_bool("T4-10 agent.delete event exists", evt is not None and evt["resource_id"] == agent2["id"])

# ---------------------------------------------------------------------------
# QUERY FILTERS
# ---------------------------------------------------------------------------

print("\n=== Query Filters ===")

s, data = _req("GET", AUDIT, "/audit/events?action=agent.create", ADMIN_ID)
T("T4-11 filter by action", s, 200)
if s == 200:
    T_bool("T4-12 all results are agent.create", all(e["action"] == "agent.create" for e in data["items"]))
else:
    T_bool("T4-12 all results are agent.create", False)

s, data = _req("GET", AUDIT, "/audit/events?resource_type=workspace", ADMIN_ID)
T("T4-13 filter by resource_type", s, 200)

# ---------------------------------------------------------------------------
# ACCESS CONTROL
# ---------------------------------------------------------------------------

print("\n=== Audit Access Control ===")

# Non-admin cannot view audit events
s, _ = _req("GET", AUDIT, "/audit/events", uid_a)
T("T4-14 non-admin GET /audit/events", s, 403)

# Admin can
s, _ = _req("GET", AUDIT, "/audit/events", ADMIN_ID)
T("T4-15 admin GET /audit/events", s, 200)

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

print(f"\n{'=' * 50}")
passed = sum(1 for _, ok, _, _ in results if ok)
total = len(results)
print(f"Phase 4 Audit Events: {passed}/{total} passed")

if passed < total:
    print("\nFailed tests:")
    for name, ok, actual, expected in results:
        if not ok:
            print(f"  FAIL {name}: got {actual}, expected {expected}")

sys.exit(0 if passed == total else 1)
