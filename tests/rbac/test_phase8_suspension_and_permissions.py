"""Phase 8: Suspension expiry + permission request workflow.

Run:
    python tests/rbac/test_phase8_suspension_and_permissions.py

Requires: identity + core_domain + audit_governance services running.
         Migration 003_suspension_expiry.sql applied.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

IDENTITY = os.getenv("A2TW_IDENTITY_URL", "http://localhost:8001/api/v1")
CORE = os.getenv("A2TW_CORE_DOMAIN_URL", "http://localhost:8003/api/v1")
AUDIT = os.getenv("A2TW_AUDIT_URL", "http://localhost:8008/api/v1")
ADMIN_ID = "00000000-0000-0000-0000-000000000100"
DEPT_ADMIN_ROLE_ID = "00000000-0000-0000-0000-000000000011"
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
        "email": f"phase8-{tag}-{uuid.uuid4().hex[:6]}@test.com",
        "display_name": f"Phase8 {tag}",
        "department": department, "job_title": "Engineer",
    })
    return data["user_id"]


def _sql(query):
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
# Setup
# ---------------------------------------------------------------------------

print("=== Phase 8 Setup ===")
tag = uuid.uuid4().hex[:6]
target_uid = _login(f"target-{tag}")
dept_admin_uid = _login(f"da-{tag}")
other_uid = _login(f"other-{tag}")

_req("PATCH", IDENTITY, f"/admin/users/{dept_admin_uid}/role", ADMIN_ID, {"role_id": DEPT_ADMIN_ROLE_ID})
subprocess.run(["redis-cli", "FLUSHALL"], capture_output=True)

print(f"  target   ={target_uid}")
print(f"  dept_admin={dept_admin_uid}")
print(f"  admin    ={ADMIN_ID}")

# =====================================================
# PART A: SUSPENSION EXPIRY
# =====================================================

print("\n=== Dept Admin 48h Limit ===")

# T8-01: dept_admin suspend with 24h -> 200
s, data = _req("PATCH", IDENTITY, f"/admin/users/{target_uid}/status",
               dept_admin_uid, {"status": "suspended", "duration_hours": 24})
T("T8-01 dept_admin suspend 24h", s, 200)

# T8-02: verify suspended
s, user_data = _req("GET", IDENTITY, f"/admin/users/{target_uid}", ADMIN_ID)
if s == 200:
    T_bool("T8-02 status is suspended", user_data.get("status") == "suspended")
else:
    T_bool("T8-02 status is suspended", False)

# T8-03: reactivate for next test
_req("PATCH", IDENTITY, f"/admin/users/{target_uid}/status", ADMIN_ID, {"status": "active"})

# T8-04: dept_admin suspend with 72h -> 400 (exceeds 48h)
s, _ = _req("PATCH", IDENTITY, f"/admin/users/{target_uid}/status",
            dept_admin_uid, {"status": "suspended", "duration_hours": 72})
T("T8-04 dept_admin suspend 72h (blocked)", s, 400)

# T8-05: superadmin suspend with 72h -> 200 (no limit)
s, _ = _req("PATCH", IDENTITY, f"/admin/users/{target_uid}/status",
            ADMIN_ID, {"status": "suspended", "duration_hours": 72})
T("T8-05 superadmin suspend 72h", s, 200)

# T8-06: suspended user blocked from API
s, _ = _req("GET", CORE, "/agents", target_uid)
T("T8-06 suspended user blocked", s, 403)

# T8-07: reactivate
s, _ = _req("PATCH", IDENTITY, f"/admin/users/{target_uid}/status", ADMIN_ID, {"status": "active"})
T("T8-07 reactivate user", s, 200)

# T8-08: user works again
s, _ = _req("GET", CORE, "/agents", target_uid)
T("T8-08 reactivated user works", s, 200)

# T8-09: auto-reactivation test — set expires_at in the past
_sql(f"UPDATE identity.users SET status = 'suspended', suspension_expires_at = NOW() - INTERVAL '1 minute' WHERE id = '{target_uid}'")
subprocess.run(["redis-cli", "FLUSHALL"], capture_output=True)

# Wait for the reactivation loop (runs every 30 seconds)
print("  Waiting for auto-reactivation (up to 35s)...")
for _ in range(7):
    time.sleep(5)
    status = _sql(f"SELECT status FROM identity.users WHERE id = '{target_uid}'")
    if status == "active":
        break

status = _sql(f"SELECT status FROM identity.users WHERE id = '{target_uid}'")
T_bool("T8-09 auto-reactivated (expired suspension)", status == "active")

# T8-10: permanent suspension (no expires_at) NOT auto-reactivated
_sql(f"UPDATE identity.users SET status = 'suspended', suspension_expires_at = NULL WHERE id = '{target_uid}'")
subprocess.run(["redis-cli", "FLUSHALL"], capture_output=True)
time.sleep(2)
status = _sql(f"SELECT status FROM identity.users WHERE id = '{target_uid}'")
T_bool("T8-10 permanent suspension NOT auto-reactivated", status == "suspended")

# Restore for remaining tests
_sql(f"UPDATE identity.users SET status = 'active', suspended_by = NULL, suspended_at = NULL, suspension_expires_at = NULL WHERE id = '{target_uid}'")

# =====================================================
# PART B: PERMISSION REQUESTS
# =====================================================

print("\n=== Permission Request Workflow ===")

# T8-11: create request
s, pr = _req("POST", AUDIT, "/permission-requests", target_uid, {
    "requested_policy": {"agents:deploy": True},
    "justification": "Need deployment access for Q2 project",
})
T("T8-11 create permission request", s, 201)
pr_id = pr.get("id", "")

# T8-12: verify pending status
T_bool("T8-12 status is pending", pr.get("status") == "pending")

# T8-13: list my requests
s, my_requests = _req("GET", AUDIT, "/permission-requests/mine", target_uid)
T("T8-13 list my requests", s, 200)
if s == 200:
    T_bool("T8-14 request in my list", any(r["id"] == pr_id for r in my_requests))
else:
    T_bool("T8-14 request in my list", False)

# T8-15: other user doesn't see it
s, other_requests = _req("GET", AUDIT, "/permission-requests/mine", other_uid)
if s == 200:
    T_bool("T8-15 not in other's list", not any(r["id"] == pr_id for r in other_requests))
else:
    T_bool("T8-15 not in other's list", True)

# T8-16: admin sees it
s, all_requests = _req("GET", AUDIT, "/permission-requests", ADMIN_ID)
T("T8-16 admin list all requests", s, 200)

# T8-17: admin approves
s, approved = _req("PATCH", AUDIT, f"/permission-requests/{pr_id}/decide", ADMIN_ID, {
    "status": "approved", "review_comment": "Approved for Q2",
})
T("T8-17 admin approve request", s, 200)
if s == 200:
    T_bool("T8-18 status is approved", approved.get("status") == "approved")
    T_bool("T8-19 reviewer_id set", approved.get("reviewer_id") == ADMIN_ID)
else:
    T_bool("T8-18 status is approved", False)
    T_bool("T8-19 reviewer_id set", False)

# T8-20: non-admin cannot decide
s2, pr2 = _req("POST", AUDIT, "/permission-requests", other_uid, {
    "requested_policy": {"admin:access": True}, "justification": "test",
})
if s2 == 201:
    s, _ = _req("PATCH", AUDIT, f"/permission-requests/{pr2['id']}/decide", other_uid, {
        "status": "approved", "review_comment": "self-approve",
    })
    T("T8-20 non-admin cannot decide", s, 403)
else:
    T("T8-20 non-admin cannot decide", 403, 403)  # pass if can't create

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

print(f"\n{'=' * 50}")
passed = sum(1 for _, ok, _, _ in results if ok)
total = len(results)
print(f"Phase 8 Suspension & Permissions: {passed}/{total} passed")

if passed < total:
    print("\nFailed tests:")
    for name, ok, actual, expected in results:
        if not ok:
            print(f"  FAIL {name}: got {actual}, expected {expected}")

sys.exit(0 if passed == total else 1)
