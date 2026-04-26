"""Phase 3: Permission enforcement for readonly and dept_admin roles.

Tests:
  - Readonly user (level 3) can GET but cannot POST/PATCH/DELETE
  - Dept_admin with specific permissions can act; without cannot
  - Superadmin unchanged
  - Regular user (level 2) can CRUD their own resources

Run:
    python tests/rbac/test_phase3_permissions.py

Requires: identity + core_domain + guardrail + deployment services running.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
import uuid

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

IDENTITY = os.getenv("A2TW_IDENTITY_URL", "http://localhost:8001/api/v1")
CORE = os.getenv("A2TW_CORE_DOMAIN_URL", "http://localhost:8003/api/v1")
GUARDRAIL = os.getenv("A2TW_GUARDRAIL_URL", "http://localhost:8006/api/v1")
DEPLOYMENT = os.getenv("A2TW_DEPLOYMENT_URL", "http://localhost:8005/api/v1")
ADMIN_ID = "00000000-0000-0000-0000-000000000100"
READONLY_ROLE_ID = "00000000-0000-0000-0000-000000000013"
DEPT_ADMIN_ROLE_ID = "00000000-0000-0000-0000-000000000011"
USER_ROLE_ID = "00000000-0000-0000-0000-000000000012"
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


def _login(tag, department="Engineering"):
    _, data = _req("POST", IDENTITY, "/auth/dev-login", body={
        "email": f"phase3-{tag}-{uuid.uuid4().hex[:6]}@test.com",
        "display_name": f"Phase3 {tag}",
        "department": department, "job_title": "Engineer",
    })
    return data["user_id"]


def _assign_role(target_user_id, role_id):
    """Assign role via admin endpoint."""
    return _req("PATCH", IDENTITY, f"/admin/users/{target_user_id}/role",
                ADMIN_ID, {"role_id": role_id})


results: list[tuple[str, bool, int, int]] = []


def T(name, actual, expected):
    ok = actual == expected
    results.append((name, ok, actual, expected))
    print(f"  {'PASS' if ok else 'FAIL'} {name} (got {actual}, expected {expected})")


# ---------------------------------------------------------------------------
# Setup: create users and assign roles
# ---------------------------------------------------------------------------

print("=== Phase 3 Setup ===")
readonly_uid = _login("readonly")
dept_admin_uid = _login("dept_admin")
regular_uid = _login("regular")

# Assign roles
s, _ = _assign_role(readonly_uid, READONLY_ROLE_ID)
assert s == 200, f"Failed to assign readonly role: {_}"
s, _ = _assign_role(dept_admin_uid, DEPT_ADMIN_ROLE_ID)
assert s == 200, f"Failed to assign dept_admin role: {_}"
# regular_uid already has "user" role from dev-login

print(f"  readonly  ={readonly_uid} (level 3)")
print(f"  dept_admin={dept_admin_uid} (level 1)")
print(f"  regular   ={regular_uid} (level 2)")
print(f"  admin     ={ADMIN_ID} (level 0)")

# ---------------------------------------------------------------------------
# READONLY CANNOT WRITE
# ---------------------------------------------------------------------------

print("\n=== Readonly User Blocked from Write Operations ===")

s, _ = _req("POST", CORE, "/agents", readonly_uid, {
    "name": "readonly-agent", "role_type": "custom",
    "model_id": "anthropic.claude-sonnet-4-6-v1",
})
T("T3-01 readonly POST /agents", s, 403)

s, _ = _req("GET", CORE, "/agents", readonly_uid)
T("T3-02 readonly GET /agents", s, 200)

s, _ = _req("POST", CORE, "/mobs", readonly_uid, {
    "name": "readonly-mob", "topology_type": "parallel",
})
T("T3-03 readonly POST /mobs", s, 403)

s, _ = _req("GET", CORE, "/mobs", readonly_uid)
T("T3-04 readonly GET /mobs", s, 200)

s, _ = _req("POST", CORE, "/workspaces", readonly_uid, {
    "name": "readonly-ws", "business_scenario": "test",
})
T("T3-05 readonly POST /workspaces", s, 403)

s, _ = _req("GET", CORE, "/workspaces", readonly_uid)
T("T3-06 readonly GET /workspaces", s, 200)

s, _ = _req("POST", GUARDRAIL, "/guardrails", readonly_uid, {
    "name": "readonly-gr", "scope_type": "input",
    "rules": {}, "is_mandatory": False,
})
T("T3-07 readonly POST /guardrails", s, 403)

s, _ = _req("POST", DEPLOYMENT, "/deployments/build", readonly_uid, {
    "proposal_id": str(uuid.uuid4()), "workspace_id": str(uuid.uuid4()),
})
T("T3-08 readonly POST /deployments/build", s, 403)

# ---------------------------------------------------------------------------
# DEPT_ADMIN WITH PERMISSIONS
# ---------------------------------------------------------------------------

print("\n=== Dept Admin With Permissions ===")

# dept_admin has agents:* so can CRUD agents
s, agent = _req("POST", CORE, "/agents", dept_admin_uid, {
    "name": "da-agent", "role_type": "custom",
    "model_id": "anthropic.claude-sonnet-4-6-v1",
})
T("T3-09 dept_admin POST /agents (has agents:*)", s, 201)
da_agent_id = agent.get("id", "")

s, _ = _req("PATCH", CORE, f"/agents/{da_agent_id}", dept_admin_uid, {"name": "da-agent-v2"})
T("T3-10 dept_admin PATCH /agents", s, 200)

s, _ = _req("DELETE", CORE, f"/agents/{da_agent_id}", dept_admin_uid)
T("T3-11 dept_admin DELETE /agents", s, 204)

# dept_admin has guardrails:manage
s, gr = _req("POST", GUARDRAIL, "/guardrails", dept_admin_uid, {
    "name": "da-guardrail", "scope_type": "input",
    "rules": {"block_pii": True}, "is_mandatory": False,
})
T("T3-12 dept_admin POST /guardrails (has guardrails:manage)", s, 201)

# dept_admin has deployments:manage
s, _ = _req("POST", DEPLOYMENT, "/deployments/build", dept_admin_uid, {
    "proposal_id": str(uuid.uuid4()), "workspace_id": str(uuid.uuid4()),
})
T("T3-13 dept_admin POST /deployments/build (has deployments:manage)", s, 201)

# ---------------------------------------------------------------------------
# REGULAR USER
# ---------------------------------------------------------------------------

print("\n=== Regular User (level 2) ===")

s, agent = _req("POST", CORE, "/agents", regular_uid, {
    "name": "reg-agent", "role_type": "custom",
    "model_id": "anthropic.claude-sonnet-4-6-v1",
})
T("T3-14 regular POST /agents (has agents:create)", s, 201)

s, _ = _req("GET", CORE, "/agents", regular_uid)
T("T3-15 regular GET /agents (has agents:read)", s, 200)

s, ws = _req("POST", CORE, "/workspaces", regular_uid, {
    "name": "reg-ws", "business_scenario": "test",
})
T("T3-16 regular POST /workspaces (has workspaces:create)", s, 201)

# ---------------------------------------------------------------------------
# SUPERADMIN UNCHANGED
# ---------------------------------------------------------------------------

print("\n=== Superadmin Unchanged ===")

s, _ = _req("POST", CORE, "/agents", ADMIN_ID, {
    "name": "admin-agent", "role_type": "custom",
    "model_id": "anthropic.claude-sonnet-4-6-v1",
})
T("T3-17 superadmin POST /agents", s, 201)

s, _ = _req("POST", DEPLOYMENT, "/deployments/build", ADMIN_ID, {
    "proposal_id": str(uuid.uuid4()), "workspace_id": str(uuid.uuid4()),
})
T("T3-18 superadmin POST /deployments/build", s, 201)

# ---------------------------------------------------------------------------
# REGRESSION: Phase 1 & 2 still work for regular user
# ---------------------------------------------------------------------------

print("\n=== Regression ===")

# Regular user creates and gets own agent
s, ragent = _req("POST", CORE, "/agents", regular_uid, {
    "name": "reg-regression", "role_type": "custom",
    "model_id": "anthropic.claude-sonnet-4-6-v1",
})
assert s == 201
s, _ = _req("GET", CORE, f"/agents/{ragent['id']}", regular_uid)
T("T3-19 regular GET own agent (regression)", s, 200)

# Readonly can GET the list (empty since no own agents)
s, _ = _req("GET", CORE, "/agents", readonly_uid)
T("T3-20 readonly GET list (regression)", s, 200)

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

print(f"\n{'=' * 50}")
passed = sum(1 for _, ok, _, _ in results if ok)
total = len(results)
print(f"Phase 3 Permissions: {passed}/{total} passed")

if passed < total:
    print("\nFailed tests:")
    for name, ok, actual, expected in results:
        if not ok:
            print(f"  FAIL {name}: got {actual}, expected {expected}")

sys.exit(0 if passed == total else 1)
