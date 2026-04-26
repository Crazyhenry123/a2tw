"""Phase 1: Ownership verification for core_domain GET + sub-resource endpoints.

Setup: Create 2 regular users (user_A, user_B) via dev-login.
       The seeded superadmin is used as the admin user.
       user_A creates resources. user_B tries to access them -> should get 404 (not 403,
       because returning 404 prevents resource enumeration).
       admin should bypass ownership.

Run:
    python tests/rbac/test_phase1_ownership_core_domain.py

Requires: identity + core_domain services running, DB initialized with init-schemas.sql.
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

IDENTITY_BASE = os.getenv("A2TW_IDENTITY_URL", "http://localhost:8001/api/v1")
CORE_DOMAIN_BASE = os.getenv("A2TW_CORE_DOMAIN_URL", "http://localhost:8003/api/v1")
ADMIN_USER_ID = "00000000-0000-0000-0000-000000000100"  # seeded superadmin
TIMEOUT = 10

# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


def _req(
    method: str,
    base: str,
    path: str,
    user_id: str | None = None,
    body: dict | None = None,
) -> tuple[int, dict]:
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if user_id:
        headers["X-Dev-User-Id"] = user_id
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(
        f"{base}{path}", data=data, headers=headers, method=method
    )
    try:
        resp = urllib.request.urlopen(req, timeout=TIMEOUT)
        raw = resp.read()
        return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, json.loads(raw) if raw else {}


def _login(tag: str, department: str = "Engineering") -> str:
    """Create a test user via dev-login and return user_id."""
    _, data = _req(
        "POST",
        IDENTITY_BASE,
        "/auth/dev-login",
        body={
            "email": f"phase1-{tag}-{uuid.uuid4().hex[:6]}@test.com",
            "display_name": f"Phase1 {tag}",
            "department": department,
            "job_title": "Engineer",
        },
    )
    return data["user_id"]


# ---------------------------------------------------------------------------
# Test runner
# ---------------------------------------------------------------------------

results: list[tuple[str, bool, int, int]] = []


def T(name: str, actual_status: int, expected_status: int) -> None:
    ok = actual_status == expected_status
    results.append((name, ok, actual_status, expected_status))
    mark = "PASS" if ok else "FAIL"
    print(f"  {mark} {name} (got {actual_status}, expected {expected_status})")


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

print("=== Phase 1 Setup ===")
uid_a = _login("userA")
uid_b = _login("userB")
admin_id = ADMIN_USER_ID
print(f"  user_a={uid_a}")
print(f"  user_b={uid_b}")
print(f"  admin ={admin_id}")

# ---------------------------------------------------------------------------
# AGENTS
# ---------------------------------------------------------------------------

print("\n=== Agent Ownership ===")
s, agent = _req(
    "POST",
    CORE_DOMAIN_BASE,
    "/agents",
    uid_a,
    {"name": "A-agent", "role_type": "custom", "model_id": "anthropic.claude-sonnet-4-6-v1"},
)
assert s == 201, f"Failed to create agent: {agent}"
agent_id = agent["id"]

# T1-01: owner GET own agent
s, _ = _req("GET", CORE_DOMAIN_BASE, f"/agents/{agent_id}", uid_a)
T("T1-01 owner GET agent", s, 200)

# T1-02: non-owner GET -> 404 (ownership filter returns no row)
s, _ = _req("GET", CORE_DOMAIN_BASE, f"/agents/{agent_id}", uid_b)
T("T1-02 non-owner GET agent", s, 404)

# T1-03: admin GET -> 200 (admin bypasses ownership)
s, _ = _req("GET", CORE_DOMAIN_BASE, f"/agents/{agent_id}", admin_id)
T("T1-03 admin GET agent", s, 200)

# T1-04: non-owner bind_skills -> 403
s, _ = _req("PUT", CORE_DOMAIN_BASE, f"/agents/{agent_id}/skills", uid_b, {"skill_ids": []})
T("T1-04 non-owner bind_skills", s, 403)

# T1-05: owner bind_skills -> 200
s, _ = _req("PUT", CORE_DOMAIN_BASE, f"/agents/{agent_id}/skills", uid_a, {"skill_ids": []})
T("T1-05 owner bind_skills", s, 200)

# T1-06: non-owner update_harness -> 403
s, _ = _req(
    "PUT",
    CORE_DOMAIN_BASE,
    f"/agents/{agent_id}/harness",
    uid_b,
    {"timeout": {"max_ms": 5000}},
)
T("T1-06 non-owner update_harness", s, 403)

# T1-07: owner update_harness -> 200
s, _ = _req(
    "PUT",
    CORE_DOMAIN_BASE,
    f"/agents/{agent_id}/harness",
    uid_a,
    {"timeout": {"max_ms": 5000}},
)
T("T1-07 owner update_harness", s, 200)

# ---------------------------------------------------------------------------
# MOBS
# ---------------------------------------------------------------------------

print("\n=== MOB Ownership ===")
s, mob = _req(
    "POST",
    CORE_DOMAIN_BASE,
    "/mobs",
    uid_a,
    {"name": "A-mob", "topology_type": "parallel"},
)
assert s == 201, f"Failed to create MOB: {mob}"
mob_id = mob["id"]

# T1-08: non-owner GET mob -> 404
s, _ = _req("GET", CORE_DOMAIN_BASE, f"/mobs/{mob_id}", uid_b)
T("T1-08 non-owner GET mob", s, 404)

# T1-09: admin GET mob -> 200
s, _ = _req("GET", CORE_DOMAIN_BASE, f"/mobs/{mob_id}", admin_id)
T("T1-09 admin GET mob", s, 200)

# T1-10: non-owner add_member -> 403
s, _ = _req(
    "POST",
    CORE_DOMAIN_BASE,
    f"/mobs/{mob_id}/members",
    uid_b,
    {"agent_id": agent_id},
)
T("T1-10 non-owner add_member", s, 403)

# T1-11: owner add_member -> 200
s, _ = _req(
    "POST",
    CORE_DOMAIN_BASE,
    f"/mobs/{mob_id}/members",
    uid_a,
    {"agent_id": agent_id},
)
T("T1-11 owner add_member", s, 200)

# T1-12: non-owner remove_member -> 403
s, _ = _req("DELETE", CORE_DOMAIN_BASE, f"/mobs/{mob_id}/members/{agent_id}", uid_b)
T("T1-12 non-owner remove_member", s, 403)

# ---------------------------------------------------------------------------
# WORKSPACES
# ---------------------------------------------------------------------------

print("\n=== Workspace Ownership ===")
s, ws = _req(
    "POST",
    CORE_DOMAIN_BASE,
    "/workspaces",
    uid_a,
    {"name": "A-ws", "business_scenario": "test"},
)
assert s == 201, f"Failed to create workspace: {ws}"
ws_id = ws["id"]

# T1-13: non-owner GET workspace -> 404
s, _ = _req("GET", CORE_DOMAIN_BASE, f"/workspaces/{ws_id}", uid_b)
T("T1-13 non-owner GET workspace", s, 404)

# T1-14: admin GET workspace -> 200
s, _ = _req("GET", CORE_DOMAIN_BASE, f"/workspaces/{ws_id}", admin_id)
T("T1-14 admin GET workspace", s, 200)

# T1-15: non-owner assign_mob -> 403
s, _ = _req(
    "POST",
    CORE_DOMAIN_BASE,
    f"/workspaces/{ws_id}/mobs",
    uid_b,
    {"mob_id": mob_id},
)
T("T1-15 non-owner assign_mob", s, 403)

# T1-16: owner assign_mob -> 200
s, _ = _req(
    "POST",
    CORE_DOMAIN_BASE,
    f"/workspaces/{ws_id}/mobs",
    uid_a,
    {"mob_id": mob_id},
)
T("T1-16 owner assign_mob", s, 200)

# T1-17: non-owner readiness -> 404
s, _ = _req("GET", CORE_DOMAIN_BASE, f"/workspaces/{ws_id}/readiness", uid_b)
T("T1-17 non-owner readiness", s, 404)

# ---------------------------------------------------------------------------
# REGRESSION: existing update/delete still works
# ---------------------------------------------------------------------------

print("\n=== Regression ===")

# T1-18: owner update agent
s, _ = _req("PATCH", CORE_DOMAIN_BASE, f"/agents/{agent_id}", uid_a, {"name": "A-agent-updated"})
T("T1-18 owner update agent (regression)", s, 200)

# T1-19: owner delete agent (create a throwaway first)
s2, agent2 = _req(
    "POST",
    CORE_DOMAIN_BASE,
    "/agents",
    uid_a,
    {"name": "A-delete-me", "role_type": "custom", "model_id": "anthropic.claude-sonnet-4-6-v1"},
)
assert s2 == 201
s, _ = _req("DELETE", CORE_DOMAIN_BASE, f"/agents/{agent2['id']}", uid_a)
T("T1-19 owner delete agent (regression)", s, 204)

# T1-20: non-owner update -> 404 (because WHERE user_id mismatch returns 0 rows)
s, _ = _req("PATCH", CORE_DOMAIN_BASE, f"/agents/{agent_id}", uid_b, {"name": "hacked"})
T("T1-20 non-owner update agent (regression)", s, 404)

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

print(f"\n{'=' * 50}")
passed = sum(1 for _, ok, _, _ in results if ok)
total = len(results)
print(f"Phase 1 Ownership: {passed}/{total} passed")

if passed < total:
    print("\nFailed tests:")
    for name, ok, actual, expected in results:
        if not ok:
            print(f"  FAIL {name}: got {actual}, expected {expected}")

sys.exit(0 if passed == total else 1)
