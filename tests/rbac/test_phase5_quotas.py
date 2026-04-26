"""Phase 5: User quota + department throttle enforcement.

Tests: quota consume/release on agent/workspace CRUD, per-workspace MOB limit,
       department throttle enforcement.

Run:
    python tests/rbac/test_phase5_quotas.py

Requires: identity + core_domain services running.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
import uuid

IDENTITY = os.getenv("A2TW_IDENTITY_URL", "http://localhost:8001/api/v1")
CORE = os.getenv("A2TW_CORE_DOMAIN_URL", "http://localhost:8003/api/v1")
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


def _login(tag, department="QuotaTestDept"):
    _, data = _req("POST", IDENTITY, "/auth/dev-login", body={
        "email": f"phase5-{tag}-{uuid.uuid4().hex[:6]}@test.com",
        "display_name": f"Phase5 {tag}",
        "department": department, "job_title": "Engineer",
    })
    return data["user_id"]


def _sql(query):
    """Run raw SQL via psql. Helper for test setup."""
    import subprocess
    result = subprocess.run(
        ["psql", "-h", "localhost", "-d", "agent2theworld", "-t", "-A", "-c", query],
        capture_output=True, text=True,
    )
    return result.stdout.strip()


results: list[tuple[str, bool, int, int]] = []


def T(name, actual, expected):
    ok = actual == expected
    results.append((name, ok, actual, expected))
    print(f"  {'PASS' if ok else 'FAIL'} {name} (got {actual}, expected {expected})")


def T_bool(name, condition):
    results.append((name, condition, 1 if condition else 0, 1))
    print(f"  {'PASS' if condition else 'FAIL'} {name}")


# ---------------------------------------------------------------------------
# Setup: create a quota template with very low limits
# ---------------------------------------------------------------------------

print("=== Phase 5 Setup ===")

# Create tight quota template via admin API: max_agents=3, max_workspaces=2, max_mobs_per_workspace=2
tag = uuid.uuid4().hex[:6]
s, qt = _req("POST", IDENTITY, "/admin/quotas", ADMIN_ID, {
    "name": f"phase5-tight-{tag}",
    "max_workspaces": 2, "max_mobs_per_workspace": 2, "max_agents": 3,
    "max_deployed_systems": 1, "monthly_token_limit": 1000000,
    "storage_limit_bytes": 1073741824,
})
assert s == 201, f"Failed to create quota template: {qt}"
tight_qt_id = qt["id"]
print(f"  tight quota template: {tight_qt_id}")

# Create a role with this template via admin API
s, role = _req("POST", IDENTITY, "/admin/roles", ADMIN_ID, {
    "name": f"phase5-user-{tag}",
    "level": 2,
    "permissions": [
        "agents:create", "agents:read", "agents:update", "agents:delete",
        "mobs:create", "mobs:read", "mobs:update", "mobs:delete",
        "workspaces:create", "workspaces:read", "workspaces:update", "workspaces:delete",
        "guardrails:manage", "credentials:manage", "generator:create", "deployments:manage",
    ],
    "quota_template_id": tight_qt_id,
})
assert s == 201, f"Failed to create role: {role}"
tight_role_id = role["id"]
print(f"  tight role: {tight_role_id}")

# Create test user with unique email (fresh quota) and assign tight role
uid = _login(f"quota-{tag}")
_req("PATCH", IDENTITY, f"/admin/users/{uid}/role", ADMIN_ID, {"role_id": tight_role_id})
# Clear any existing quota_usage for this user
_sql(f"DELETE FROM identity.quota_usage WHERE user_id = '{uid}'")
print(f"  test user: {uid}")

# Set department throttle for QuotaTestDept
_sql(
    "INSERT INTO governance.department_throttles (department, max_agents, max_mobs, max_workspaces)"
    " VALUES ('QuotaTestDept', 5, 5, 4)"
    " ON CONFLICT (department) DO UPDATE SET max_agents=5, max_mobs=5, max_workspaces=4"
)
print(f"  dept throttle: QuotaTestDept (max_agents=5)")

# Clean up any leftover data from previous test runs in QuotaTestDept
import subprocess
_sql("DELETE FROM agents.agents WHERE user_id IN (SELECT id FROM identity.users WHERE department = 'QuotaTestDept')")
_sql("DELETE FROM mobs.mobs WHERE user_id IN (SELECT id FROM identity.users WHERE department = 'QuotaTestDept')")
_sql("DELETE FROM workspaces.workspace_mobs WHERE workspace_id IN (SELECT id FROM workspaces.workspaces WHERE user_id IN (SELECT id FROM identity.users WHERE department = 'QuotaTestDept'))")
_sql("DELETE FROM workspaces.workspaces WHERE user_id IN (SELECT id FROM identity.users WHERE department = 'QuotaTestDept')")

# Flush redis to clear any cached quota data
subprocess.run(["redis-cli", "FLUSHALL"], capture_output=True)

# ---------------------------------------------------------------------------
# USER QUOTA: AGENTS (max=3)
# ---------------------------------------------------------------------------

print("\n=== User Quota: Agents (max=3) ===")
agent_ids = []

for i in range(3):
    s, agent = _req("POST", CORE, "/agents", uid, {
        "name": f"q-agent-{i}", "role_type": "custom",
        "model_id": "anthropic.claude-sonnet-4-6-v1",
    })
    T(f"T5-0{i+1} create agent {i+1}/3", s, 201)
    if s == 201:
        agent_ids.append(agent["id"])

# 4th agent should fail
s, _ = _req("POST", CORE, "/agents", uid, {
    "name": "q-agent-over", "role_type": "custom",
    "model_id": "anthropic.claude-sonnet-4-6-v1",
})
T("T5-04 create agent 4/3 (quota exceeded)", s, 429)

# Delete one, then create should succeed
assert len(agent_ids) >= 1, "Need at least 1 agent to test delete"
s, _ = _req("DELETE", CORE, f"/agents/{agent_ids[-1]}", uid)
T("T5-05 delete agent (release quota)", s, 204)
agent_ids.pop()

s, agent = _req("POST", CORE, "/agents", uid, {
    "name": "q-agent-after-release", "role_type": "custom",
    "model_id": "anthropic.claude-sonnet-4-6-v1",
})
T("T5-06 create agent after release", s, 201)
if s == 201:
    agent_ids.append(agent["id"])

# ---------------------------------------------------------------------------
# USER QUOTA: WORKSPACES (max=2)
# ---------------------------------------------------------------------------

print("\n=== User Quota: Workspaces (max=2) ===")
ws_ids = []

for i in range(2):
    s, ws = _req("POST", CORE, "/workspaces", uid, {
        "name": f"q-ws-{i}", "business_scenario": "quota-test",
    })
    T(f"T5-0{i+7} create workspace {i+1}/2", s, 201)
    if s == 201:
        ws_ids.append(ws["id"])

s, _ = _req("POST", CORE, "/workspaces", uid, {
    "name": "q-ws-over", "business_scenario": "quota-test",
})
T("T5-09 create workspace 3/2 (quota exceeded)", s, 429)

# ---------------------------------------------------------------------------
# PER-WORKSPACE MOB LIMIT (max_mobs_per_workspace=2)
# ---------------------------------------------------------------------------

print("\n=== Per-Workspace MOB Limit (max=2) ===")

# Create mobs
mob_ids = []
for i in range(3):
    s, mob = _req("POST", CORE, "/mobs", uid, {
        "name": f"q-mob-{i}", "topology_type": "parallel",
    })
    if s == 201:
        mob_ids.append(mob["id"])

s, _ = _req("POST", CORE, f"/workspaces/{ws_ids[0]}/mobs", uid, {"mob_id": mob_ids[0]})
T("T5-10 assign mob 1 to ws", s, 200)

s, _ = _req("POST", CORE, f"/workspaces/{ws_ids[0]}/mobs", uid, {"mob_id": mob_ids[1]})
T("T5-11 assign mob 2 to ws", s, 200)

s, _ = _req("POST", CORE, f"/workspaces/{ws_ids[0]}/mobs", uid, {"mob_id": mob_ids[2]})
T("T5-12 assign mob 3 to ws (limit exceeded)", s, 429)

# Different workspace should work
s, _ = _req("POST", CORE, f"/workspaces/{ws_ids[1]}/mobs", uid, {"mob_id": mob_ids[0]})
T("T5-13 assign mob to different ws", s, 200)

# ---------------------------------------------------------------------------
# DEPARTMENT THROTTLE
# ---------------------------------------------------------------------------

print("\n=== Department Throttle ===")

# Create a 2nd user in same department
uid2 = _login(f"quota2-{tag}")
_req("PATCH", IDENTITY, f"/admin/users/{uid2}/role", ADMIN_ID, {"role_id": tight_role_id})
_sql(f"DELETE FROM identity.quota_usage WHERE user_id = '{uid2}'")
subprocess.run(["redis-cli", "FLUSHALL"], capture_output=True)

# Dept throttle is 5 agents; uid already has 3, uid2 can create 2 more
s, a1 = _req("POST", CORE, "/agents", uid2, {
    "name": "u2-agent-1", "role_type": "custom", "model_id": "anthropic.claude-sonnet-4-6-v1",
})
T("T5-14 user2 create agent 1 (dept 4/5)", s, 201)

s, a2 = _req("POST", CORE, "/agents", uid2, {
    "name": "u2-agent-2", "role_type": "custom", "model_id": "anthropic.claude-sonnet-4-6-v1",
})
T("T5-15 user2 create agent 2 (dept 5/5)", s, 201)

s, _ = _req("POST", CORE, "/agents", uid2, {
    "name": "u2-agent-3", "role_type": "custom", "model_id": "anthropic.claude-sonnet-4-6-v1",
})
T("T5-16 user2 create agent 3 (dept throttle exceeded)", s, 429)

# ---------------------------------------------------------------------------
# VERIFY 429 RESPONSE FORMAT
# ---------------------------------------------------------------------------

print("\n=== 429 Response Format ===")
s, data = _req("POST", CORE, "/agents", uid2, {
    "name": "u2-format-test", "role_type": "custom", "model_id": "anthropic.claude-sonnet-4-6-v1",
})
T_bool("T5-17 429 response has detail message", s == 429 and "detail" in data)

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

print(f"\n{'=' * 50}")
passed = sum(1 for _, ok, _, _ in results if ok)
total = len(results)
print(f"Phase 5 Quotas: {passed}/{total} passed")

if passed < total:
    print("\nFailed tests:")
    for name, ok, actual, expected in results:
        if not ok:
            print(f"  FAIL {name}: got {actual}, expected {expected}")

sys.exit(0 if passed == total else 1)
