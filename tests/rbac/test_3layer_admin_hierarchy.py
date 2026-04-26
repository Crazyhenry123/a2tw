"""3-Layer Admin Hierarchy — End-to-End Tests.

Validates the Global Admin → Dept Admin → Normal User governance hierarchy
after the security hardening of admin_users, admin_roles, and admin_quotas.

Tests:
  1. admin_roles.py — only global admin can CRUD roles (dept admin gets 403)
  2. admin_quotas.py — only global admin can CRUD quota templates (dept admin gets 403)
  3. admin_users.py — dept admin is scoped to their own department:
     - list_users: sees only own dept
     - get_user: can view own dept, blocked from other dept
     - assign_role: only global admin (dept admin gets 403)
     - update_status: dept admin can suspend own dept (48h max), blocked from other dept

Run:
    python tests/rbac/test_3layer_admin_hierarchy.py

Requires: identity service running with seed data.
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

BASE = os.getenv("A2TW_BASE_URL", "http://alb.example.com")
IDENTITY = f"{BASE}/api/v1"
TIMEOUT = 15

# Seeded role IDs
SUPERADMIN_ROLE_ID = "00000000-0000-0000-0000-000000000010"
DEPT_ADMIN_ROLE_ID = "00000000-0000-0000-0000-000000000011"
USER_ROLE_ID = "00000000-0000-0000-0000-000000000012"

# Seeded users
GLOBAL_ADMIN_ID = "00000000-0000-0000-0000-000000000100"
ENG_DEPT_ADMIN_ID = "d0000000-0000-0000-0001-000000000001"  # Sarah Zhang, Engineering
ANALYTICS_DEPT_ADMIN_ID = "d0000000-0000-0000-0002-000000000001"  # David Park, Analytics
ENG_USER_ID = "d0000000-0000-0000-0001-000000000002"  # Alice Chen, Engineering
ANALYTICS_USER_ID = "d0000000-0000-0000-0002-000000000002"  # Analytics regular user


# ---------------------------------------------------------------------------
# HTTP helper
# ---------------------------------------------------------------------------

def _req(method, path, user_id=None, body=None):
    headers = {"Content-Type": "application/json"}
    if user_id:
        headers["X-Dev-User-Id"] = user_id
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(f"{IDENTITY}{path}", data=data, headers=headers, method=method)
    try:
        resp = urllib.request.urlopen(req, timeout=TIMEOUT)
        raw = resp.read()
        return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            body_json = json.loads(raw) if raw else {}
        except Exception:
            body_json = {"raw": raw.decode("utf-8", errors="replace") if raw else ""}
        return e.code, body_json


_FIRST_NAMES = ["Avery", "Jordan", "Morgan", "Riley", "Casey", "Quinn", "Reese",
                "Sutton", "Ellis", "Marlowe", "Phoenix", "Lennox", "Tatum", "Sage"]
_LAST_NAMES = ["Chen", "Patel", "Clark", "Moore", "Hill", "Nelson", "Baker",
               "Adams", "Rivera", "Kim", "Torres", "Wright", "Scott", "Lee"]
_name_idx = 0


def _realistic_name() -> str:
    global _name_idx
    first = _FIRST_NAMES[_name_idx % len(_FIRST_NAMES)]
    last = _LAST_NAMES[_name_idx % len(_LAST_NAMES)]
    _name_idx += 1
    return f"{first} {last}"


def _login(tag, department="Engineering"):
    """Create a fresh user via dev-login."""
    name = _realistic_name()
    _, data = _req("POST", "/auth/dev-login", body={
        "email": f"3layer-{tag}-{uuid.uuid4().hex[:6]}@test.com",
        "display_name": name,
        "department": department,
        "job_title": "Engineer",
    })
    return data.get("user_id")


def _assign_role(target_user_id, role_id):
    """Assign role via admin endpoint (as global admin)."""
    return _req("PATCH", f"/admin/users/{target_user_id}/role",
                GLOBAL_ADMIN_ID, {"role_id": role_id})


# ---------------------------------------------------------------------------
# Test tracking
# ---------------------------------------------------------------------------

results: list[tuple[str, bool, int, int]] = []


def T(name, actual, expected):
    ok = actual == expected
    results.append((name, ok, actual, expected))
    print(f"  {'PASS' if ok else 'FAIL'} {name} (got {actual}, expected {expected})")


def T_bool(name, condition):
    results.append((name, condition, 1 if condition else 0, 1))
    print(f"  {'PASS' if condition else 'FAIL'} {name}")


# ===========================================================================
# SETUP: Create test users for isolation
# ===========================================================================

print("=" * 70)
print("3-Layer Admin Hierarchy — End-to-End Tests")
print("=" * 70)

print("\n--- Setup ---")

# Create fresh users to avoid interfering with other tests
eng_user_tag = uuid.uuid4().hex[:6]
eng_test_user = _login(f"eng-{eng_user_tag}", "Engineering")
print(f"  Created Engineering test user: {eng_test_user}")

analytics_user_tag = uuid.uuid4().hex[:6]
analytics_test_user = _login(f"analytics-{analytics_user_tag}", "Analytics")
print(f"  Created Analytics test user: {analytics_test_user}")

eng_da_tag = uuid.uuid4().hex[:6]
eng_test_dept_admin = _login(f"eng-da-{eng_da_tag}", "Engineering")
_assign_role(eng_test_dept_admin, DEPT_ADMIN_ROLE_ID)
print(f"  Created Engineering dept admin: {eng_test_dept_admin}")

analytics_da_tag = uuid.uuid4().hex[:6]
analytics_test_dept_admin = _login(f"analytics-da-{analytics_da_tag}", "Analytics")
_assign_role(analytics_test_dept_admin, DEPT_ADMIN_ROLE_ID)
print(f"  Created Analytics dept admin: {analytics_test_dept_admin}")


# ===========================================================================
# SECTION 1: admin_roles.py — Global Admin Only
# ===========================================================================

print("\n" + "=" * 70)
print("SECTION 1: Role Management — Global Admin Only")
print("=" * 70)

# T01: Global admin CAN list roles
s, data = _req("GET", "/admin/roles", GLOBAL_ADMIN_ID)
T("T01 global admin list roles", s, 200)

# T02: Dept admin CANNOT list roles (403)
s, _ = _req("GET", "/admin/roles", eng_test_dept_admin)
T("T02 dept admin list roles → 403", s, 403)

# T03: Normal user CANNOT list roles (403)
s, _ = _req("GET", "/admin/roles", eng_test_user)
T("T03 normal user list roles → 403", s, 403)

# T04: Global admin CAN create a role
test_role_name = f"test-role-{uuid.uuid4().hex[:6]}"
s, role_data = _req("POST", "/admin/roles", GLOBAL_ADMIN_ID, {
    "name": test_role_name,
    "level": 2,
    "permissions": ["agents:read"],
})
T("T04 global admin create role", s, 201)
created_role_id = role_data.get("id", "")

# T05: Dept admin CANNOT create a role (403)
s, _ = _req("POST", "/admin/roles", eng_test_dept_admin, {
    "name": f"rogue-role-{uuid.uuid4().hex[:6]}",
    "level": 0,
    "permissions": ["*:*"],
})
T("T05 dept admin create role → 403", s, 403)

# T06: Global admin CAN get a specific role
if created_role_id:
    s, _ = _req("GET", f"/admin/roles/{created_role_id}", GLOBAL_ADMIN_ID)
    T("T06 global admin get role by ID", s, 200)
else:
    T("T06 global admin get role by ID", 0, 200)

# T07: Dept admin CANNOT get a specific role (403)
if created_role_id:
    s, _ = _req("GET", f"/admin/roles/{created_role_id}", eng_test_dept_admin)
    T("T07 dept admin get role by ID → 403", s, 403)
else:
    T("T07 dept admin get role by ID → 403", 0, 403)

# T08: Global admin CAN update a role
if created_role_id:
    s, _ = _req("PATCH", f"/admin/roles/{created_role_id}", GLOBAL_ADMIN_ID, {
        "permissions": ["agents:read", "agents:create"],
    })
    T("T08 global admin update role", s, 200)
else:
    T("T08 global admin update role", 0, 200)

# T09: Dept admin CANNOT update a role (403)
if created_role_id:
    s, _ = _req("PATCH", f"/admin/roles/{created_role_id}", eng_test_dept_admin, {
        "permissions": ["*:*"],
    })
    T("T09 dept admin update role → 403", s, 403)
else:
    T("T09 dept admin update role → 403", 0, 403)

# T10: Dept admin CANNOT delete a role (403)
if created_role_id:
    s, _ = _req("DELETE", f"/admin/roles/{created_role_id}", eng_test_dept_admin)
    T("T10 dept admin delete role → 403", s, 403)
else:
    T("T10 dept admin delete role → 403", 0, 403)

# T11: Global admin CAN delete a role (cleanup)
if created_role_id:
    s, _ = _req("DELETE", f"/admin/roles/{created_role_id}", GLOBAL_ADMIN_ID)
    T("T11 global admin delete role", s, 204)
else:
    T("T11 global admin delete role", 0, 204)


# ===========================================================================
# SECTION 2: admin_quotas.py — Global Admin Only
# ===========================================================================

print("\n" + "=" * 70)
print("SECTION 2: Quota Template Management — Global Admin Only")
print("=" * 70)

# T12: Global admin CAN list quota templates
s, _ = _req("GET", "/admin/quotas", GLOBAL_ADMIN_ID)
T("T12 global admin list quota templates", s, 200)

# T13: Dept admin CANNOT list quota templates (403)
s, _ = _req("GET", "/admin/quotas", eng_test_dept_admin)
T("T13 dept admin list quota templates → 403", s, 403)

# T14: Normal user CANNOT list quota templates (403)
s, _ = _req("GET", "/admin/quotas", eng_test_user)
T("T14 normal user list quota templates → 403", s, 403)

# T15: Global admin CAN create a quota template
qt_name = f"test-quota-{uuid.uuid4().hex[:6]}"
s, qt_data = _req("POST", "/admin/quotas", GLOBAL_ADMIN_ID, {
    "name": qt_name,
    "max_workspaces": 5,
    "max_mobs_per_workspace": 3,
    "max_agents": 10,
    "max_deployed_systems": 2,
    "monthly_token_limit": 100000,
    "storage_limit_bytes": 1073741824,
})
T("T15 global admin create quota template", s, 201)
created_qt_id = qt_data.get("id", "")

# T16: Dept admin CANNOT create a quota template (403)
s, _ = _req("POST", "/admin/quotas", eng_test_dept_admin, {
    "name": f"rogue-quota-{uuid.uuid4().hex[:6]}",
    "max_workspaces": 999,
    "max_mobs_per_workspace": 999,
    "max_agents": 999,
    "max_deployed_systems": 999,
    "monthly_token_limit": 999999999,
    "storage_limit_bytes": 999999999,
})
T("T16 dept admin create quota template → 403", s, 403)

# T17: Global admin CAN get a specific quota template
if created_qt_id:
    s, _ = _req("GET", f"/admin/quotas/{created_qt_id}", GLOBAL_ADMIN_ID)
    T("T17 global admin get quota template", s, 200)
else:
    T("T17 global admin get quota template", 0, 200)

# T18: Dept admin CANNOT get a specific quota template (403)
if created_qt_id:
    s, _ = _req("GET", f"/admin/quotas/{created_qt_id}", eng_test_dept_admin)
    T("T18 dept admin get quota template → 403", s, 403)
else:
    T("T18 dept admin get quota template → 403", 0, 403)

# T19: Global admin CAN update a quota template
if created_qt_id:
    s, _ = _req("PATCH", f"/admin/quotas/{created_qt_id}", GLOBAL_ADMIN_ID, {
        "max_workspaces": 10,
    })
    T("T19 global admin update quota template", s, 200)
else:
    T("T19 global admin update quota template", 0, 200)

# T20: Dept admin CANNOT update a quota template (403)
if created_qt_id:
    s, _ = _req("PATCH", f"/admin/quotas/{created_qt_id}", eng_test_dept_admin, {
        "max_workspaces": 999,
    })
    T("T20 dept admin update quota template → 403", s, 403)
else:
    T("T20 dept admin update quota template → 403", 0, 403)


# ===========================================================================
# SECTION 3: admin_users.py — Department Scoping
# ===========================================================================

print("\n" + "=" * 70)
print("SECTION 3: User Management — Department Scoping")
print("=" * 70)

# --- 3a: list_users ---
print("\n  --- 3a: list_users ---")

# T21: Global admin can list ALL users (no dept filter)
s, data = _req("GET", "/admin/users", GLOBAL_ADMIN_ID)
T("T21 global admin list all users", s, 200)
global_total = data.get("total", 0)

# T22: Global admin can filter by department
s, data = _req("GET", "/admin/users?department=Engineering", GLOBAL_ADMIN_ID)
T("T22 global admin filter by dept", s, 200)
eng_total = data.get("total", 0)
T_bool("T22b global total > eng total", global_total > eng_total)

# T23: Eng dept admin lists users — should ONLY see Engineering users
s, data = _req("GET", "/admin/users", eng_test_dept_admin)
T("T23 eng dept admin list users", s, 200)
dept_admin_items = data.get("items", [])
dept_admin_total = data.get("total", 0)

# Verify all returned users are in Engineering
all_eng = all(u.get("department") == "Engineering" for u in dept_admin_items)
T_bool("T24 eng dept admin sees only Engineering users", all_eng)
T_bool("T24b dept admin total matches eng total", dept_admin_total == eng_total)

# T25: Eng dept admin tries to filter by Analytics — gets overridden to own dept
s, data = _req("GET", "/admin/users?department=Analytics", eng_test_dept_admin)
T("T25 eng dept admin filter by Analytics (overridden)", s, 200)
override_items = data.get("items", [])
all_still_eng = all(u.get("department") == "Engineering" for u in override_items)
T_bool("T25b override result still Engineering only", all_still_eng)

# --- 3b: get_user ---
print("\n  --- 3b: get_user ---")

# T26: Eng dept admin can view an Engineering user
s, _ = _req("GET", f"/admin/users/{eng_test_user}", eng_test_dept_admin)
T("T26 eng dept admin view eng user", s, 200)

# T27: Eng dept admin CANNOT view an Analytics user (403)
s, _ = _req("GET", f"/admin/users/{analytics_test_user}", eng_test_dept_admin)
T("T27 eng dept admin view analytics user → 403", s, 403)

# T28: Global admin CAN view any user
s, _ = _req("GET", f"/admin/users/{analytics_test_user}", GLOBAL_ADMIN_ID)
T("T28 global admin view analytics user", s, 200)

# T29: Analytics dept admin can view their own dept user but not Engineering
s, _ = _req("GET", f"/admin/users/{analytics_test_user}", analytics_test_dept_admin)
T("T29 analytics dept admin view own dept user", s, 200)

s, _ = _req("GET", f"/admin/users/{eng_test_user}", analytics_test_dept_admin)
T("T30 analytics dept admin view eng user → 403", s, 403)

# T31: Normal user CANNOT access admin user API at all (403)
s, _ = _req("GET", f"/admin/users/{eng_test_user}", eng_test_user)
T("T31 normal user get admin user → 403", s, 403)

# --- 3c: assign_role ---
print("\n  --- 3c: assign_role (global admin only) ---")

# T32: Global admin CAN assign role
# Create a throwaway user to re-role
throwaway = _login(f"throwaway-{uuid.uuid4().hex[:6]}", "Engineering")
s, _ = _assign_role(throwaway, DEPT_ADMIN_ROLE_ID)
T("T32 global admin assign role", s, 200)

# Revert
_assign_role(throwaway, USER_ROLE_ID)

# T33: Eng dept admin CANNOT assign role (403) — even for own dept
s, _ = _req("PATCH", f"/admin/users/{eng_test_user}/role",
            eng_test_dept_admin, {"role_id": DEPT_ADMIN_ROLE_ID})
T("T33 dept admin assign role → 403", s, 403)

# T34: Eng dept admin CANNOT assign role to other dept user (403)
s, _ = _req("PATCH", f"/admin/users/{analytics_test_user}/role",
            eng_test_dept_admin, {"role_id": USER_ROLE_ID})
T("T34 dept admin assign role cross-dept → 403", s, 403)

# T35: Normal user CANNOT assign role (403)
s, _ = _req("PATCH", f"/admin/users/{eng_test_user}/role",
            eng_test_user, {"role_id": USER_ROLE_ID})
T("T35 normal user assign role → 403", s, 403)

# --- 3d: update_status (suspension) ---
print("\n  --- 3d: update_status (suspension with dept scoping) ---")

# Create users specifically for suspension tests (to avoid side effects)
suspend_target_eng = _login(f"suspend-eng-{uuid.uuid4().hex[:6]}", "Engineering")
suspend_target_analytics = _login(f"suspend-anl-{uuid.uuid4().hex[:6]}", "Analytics")

# T36: Eng dept admin CAN suspend Engineering user (with duration)
s, _ = _req("PATCH", f"/admin/users/{suspend_target_eng}/status",
            eng_test_dept_admin, {"status": "suspended", "duration_hours": 24})
T("T36 eng dept admin suspend own dept user", s, 200)

# Re-activate for further tests
_req("PATCH", f"/admin/users/{suspend_target_eng}/status",
     GLOBAL_ADMIN_ID, {"status": "active"})

# T37: Eng dept admin CANNOT suspend Analytics user (403)
s, _ = _req("PATCH", f"/admin/users/{suspend_target_analytics}/status",
            eng_test_dept_admin, {"status": "suspended", "duration_hours": 24})
T("T37 eng dept admin suspend analytics user → 403", s, 403)

# T38: Eng dept admin CANNOT suspend without duration_hours (400)
s, _ = _req("PATCH", f"/admin/users/{suspend_target_eng}/status",
            eng_test_dept_admin, {"status": "suspended"})
T("T38 dept admin suspend without duration → 400", s, 400)

# T39: Eng dept admin CANNOT suspend for > 48 hours (400)
s, _ = _req("PATCH", f"/admin/users/{suspend_target_eng}/status",
            eng_test_dept_admin, {"status": "suspended", "duration_hours": 72})
T("T39 dept admin suspend > 48h → 400", s, 400)

# T40: Global admin CAN suspend anyone without duration limit
s, _ = _req("PATCH", f"/admin/users/{suspend_target_analytics}/status",
            GLOBAL_ADMIN_ID, {"status": "suspended"})
T("T40 global admin suspend any user", s, 200)

# Re-activate
_req("PATCH", f"/admin/users/{suspend_target_analytics}/status",
     GLOBAL_ADMIN_ID, {"status": "active"})

# T41: Global admin can suspend cross-department
s, _ = _req("PATCH", f"/admin/users/{suspend_target_eng}/status",
            GLOBAL_ADMIN_ID, {"status": "suspended", "duration_hours": 100})
T("T41 global admin suspend > 48h (no limit)", s, 200)

# Re-activate
_req("PATCH", f"/admin/users/{suspend_target_eng}/status",
     GLOBAL_ADMIN_ID, {"status": "active"})

# T42: Normal user CANNOT suspend anyone (403)
s, _ = _req("PATCH", f"/admin/users/{suspend_target_eng}/status",
            eng_test_user, {"status": "suspended", "duration_hours": 1})
T("T42 normal user suspend → 403", s, 403)

# T43: Analytics dept admin CANNOT suspend Engineering user (403)
s, _ = _req("PATCH", f"/admin/users/{suspend_target_eng}/status",
            analytics_test_dept_admin, {"status": "suspended", "duration_hours": 24})
T("T43 analytics DA suspend eng user → 403", s, 403)

# T44: Analytics dept admin CAN suspend own dept user
s, _ = _req("PATCH", f"/admin/users/{suspend_target_analytics}/status",
            analytics_test_dept_admin, {"status": "suspended", "duration_hours": 12})
T("T44 analytics DA suspend own dept user", s, 200)

# Re-activate
_req("PATCH", f"/admin/users/{suspend_target_analytics}/status",
     GLOBAL_ADMIN_ID, {"status": "active"})


# ===========================================================================
# SECTION 4: Cross-cutting — Privilege Escalation Prevention
# ===========================================================================

print("\n" + "=" * 70)
print("SECTION 4: Privilege Escalation Prevention")
print("=" * 70)

# T45: Dept admin cannot create a superadmin role
s, _ = _req("POST", "/admin/roles", eng_test_dept_admin, {
    "name": f"escalation-{uuid.uuid4().hex[:6]}",
    "level": 0,
    "permissions": ["*:*"],
})
T("T45 dept admin create superadmin role → 403", s, 403)

# T46: Dept admin cannot promote themselves to superadmin
s, _ = _req("PATCH", f"/admin/users/{eng_test_dept_admin}/role",
            eng_test_dept_admin, {"role_id": SUPERADMIN_ROLE_ID})
T("T46 dept admin self-promote to superadmin → 403", s, 403)

# T47: Normal user cannot access any admin endpoint
s, _ = _req("GET", "/admin/users", eng_test_user)
T("T47 normal user list admin users → 403", s, 403)

s, _ = _req("GET", "/admin/roles", eng_test_user)
T("T48 normal user list roles → 403", s, 403)

s, _ = _req("GET", "/admin/quotas", eng_test_user)
T("T49 normal user list quotas → 403", s, 403)


# ===========================================================================
# Summary
# ===========================================================================

print(f"\n{'=' * 70}")
passed = sum(1 for _, ok, _, _ in results if ok)
total = len(results)
failed_tests = [(name, actual, expected) for name, ok, actual, expected in results if not ok]

print(f"3-Layer Admin Hierarchy: {passed}/{total} passed")

if failed_tests:
    print(f"\nFailed tests ({len(failed_tests)}):")
    for name, actual, expected in failed_tests:
        print(f"  FAIL {name}: got {actual}, expected {expected}")

sys.exit(0 if passed == total else 1)
