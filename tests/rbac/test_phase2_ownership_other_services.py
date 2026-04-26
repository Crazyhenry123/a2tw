"""Phase 2: Ownership verification for guardrail, deployment, observability services.

Note: Proposal tests are skipped in automated runs because they require a full
generation session workflow (create session -> send message -> extract proposal).
They can be tested manually or after the session endpoints are exercised.

Run:
    python tests/rbac/test_phase2_ownership_other_services.py

Requires: identity, guardrail, deployment, observability services running.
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
GUARDRAIL = os.getenv("A2TW_GUARDRAIL_URL", "http://localhost:8006/api/v1")
DEPLOYMENT = os.getenv("A2TW_DEPLOYMENT_URL", "http://localhost:8005/api/v1")
OBSERVABILITY = os.getenv("A2TW_OBSERVABILITY_URL", "http://localhost:8007/api/v1")
ADMIN_USER_ID = "00000000-0000-0000-0000-000000000100"
TIMEOUT = 10

# ---------------------------------------------------------------------------
# HTTP helpers (same pattern as Phase 1)
# ---------------------------------------------------------------------------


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
        "email": f"phase2-{tag}-{uuid.uuid4().hex[:6]}@test.com",
        "display_name": f"Phase2 {tag}",
        "department": department,
        "job_title": "Engineer",
    })
    return data["user_id"]


results: list[tuple[str, bool, int, int]] = []


def T(name, actual_status, expected_status):
    ok = actual_status == expected_status
    results.append((name, ok, actual_status, expected_status))
    print(f"  {'PASS' if ok else 'FAIL'} {name} (got {actual_status}, expected {expected_status})")


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

print("=== Phase 2 Setup ===")
uid_a = _login("userA")
uid_b = _login("userB")
admin_id = ADMIN_USER_ID
print(f"  user_a={uid_a}")
print(f"  user_b={uid_b}")
print(f"  admin ={admin_id}")

# ---------------------------------------------------------------------------
# GUARDRAILS
# ---------------------------------------------------------------------------

print("\n=== Guardrail Ownership ===")
s, gr = _req("POST", GUARDRAIL, "/guardrails", uid_a, {
    "name": "A-guardrail", "scope_type": "input",
    "rules": {"block_pii": True}, "is_mandatory": False,
})
assert s == 201, f"Failed to create guardrail: {gr}"
gr_id = gr["id"]

# T2-01: owner GET own guardrail -> 200
s, _ = _req("GET", GUARDRAIL, f"/guardrails/{gr_id}", uid_a)
T("T2-01 owner GET guardrail", s, 200)

# T2-02: non-owner GET -> 404
s, _ = _req("GET", GUARDRAIL, f"/guardrails/{gr_id}", uid_b)
T("T2-02 non-owner GET guardrail", s, 404)

# T2-03: admin GET -> 200
s, _ = _req("GET", GUARDRAIL, f"/guardrails/{gr_id}", admin_id)
T("T2-03 admin GET guardrail", s, 200)

# T2-04: non-owner PATCH -> 403
s, _ = _req("PATCH", GUARDRAIL, f"/guardrails/{gr_id}", uid_b, {"name": "hacked"})
T("T2-04 non-owner PATCH guardrail", s, 403)

# T2-05: owner PATCH -> 200
s, _ = _req("PATCH", GUARDRAIL, f"/guardrails/{gr_id}", uid_a, {"name": "A-guardrail-v2"})
T("T2-05 owner PATCH guardrail", s, 200)

# T2-06: non-owner DELETE -> 404 (0 rows affected)
s, _ = _req("DELETE", GUARDRAIL, f"/guardrails/{gr_id}", uid_b)
T("T2-06 non-owner DELETE guardrail", s, 404)

# T2-07: owner DELETE -> 204
# Create a new one to delete
s2, gr2 = _req("POST", GUARDRAIL, "/guardrails", uid_a, {
    "name": "A-delete-me", "scope_type": "output",
    "rules": {"max_length": 1000}, "is_mandatory": False,
})
assert s2 == 201
s, _ = _req("DELETE", GUARDRAIL, f"/guardrails/{gr2['id']}", uid_a)
T("T2-07 owner DELETE guardrail", s, 204)

# T2-08: admin DELETE any guardrail -> 204
s3, gr3 = _req("POST", GUARDRAIL, "/guardrails", uid_a, {
    "name": "A-admin-deletes", "scope_type": "behavioral",
    "rules": {}, "is_mandatory": False,
})
assert s3 == 201
s, _ = _req("DELETE", GUARDRAIL, f"/guardrails/{gr3['id']}", admin_id)
T("T2-08 admin DELETE guardrail", s, 204)

# ---------------------------------------------------------------------------
# DEPLOYMENTS
# ---------------------------------------------------------------------------

print("\n=== Deployment Ownership ===")
# Create a deployment as user_a
s, dep = _req("POST", DEPLOYMENT, "/deployments/build", uid_a, {
    "proposal_id": str(uuid.uuid4()),
    "workspace_id": str(uuid.uuid4()),
})
assert s == 201, f"Failed to create deployment: {dep}"
dep_id = dep["id"]

# T2-09: owner GET deployment -> 200
s, _ = _req("GET", DEPLOYMENT, f"/deployments/{dep_id}", uid_a)
T("T2-09 owner GET deployment", s, 200)

# T2-10: non-owner GET deployment -> 404
s, _ = _req("GET", DEPLOYMENT, f"/deployments/{dep_id}", uid_b)
T("T2-10 non-owner GET deployment", s, 404)

# T2-11: admin GET deployment -> 200
s, _ = _req("GET", DEPLOYMENT, f"/deployments/{dep_id}", admin_id)
T("T2-11 admin GET deployment", s, 200)

# T2-12: list deployments only shows own
s, deps_a = _req("GET", DEPLOYMENT, "/deployments", uid_a)
s2, deps_b = _req("GET", DEPLOYMENT, "/deployments", uid_b)
has_own = any(d["id"] == dep_id for d in deps_a)
not_in_other = not any(d["id"] == dep_id for d in deps_b)
ok = has_own and not_in_other
results.append(("T2-12 list scoped by user", ok, 1 if ok else 0, 1))
print(f"  {'PASS' if ok else 'FAIL'} T2-12 list scoped by user (a_has={has_own}, b_missing={not_in_other})")

# ---------------------------------------------------------------------------
# METRICS (Observability)
# ---------------------------------------------------------------------------

print("\n=== Metrics Ownership ===")
fake_dep_id = str(uuid.uuid4())

# T2-13: user_a ingests metrics -> 201
s, _ = _req("POST", OBSERVABILITY, "/metrics/ingest", uid_a, {
    "deployment_id": fake_dep_id, "metric_name": "latency_ms", "value": 150.0,
})
T("T2-13 user_a ingest metric", s, 201)

# T2-14: user_a GET own metrics -> 200 with data
s, data = _req("GET", OBSERVABILITY, f"/metrics/{fake_dep_id}", uid_a)
has_data = isinstance(data, list) and len(data) > 0
ok14 = s == 200 and has_data
results.append(("T2-14 owner GET metrics", ok14, s, 200))
print(f"  {'PASS' if ok14 else 'FAIL'} T2-14 owner GET metrics (status={s}, has_data={has_data})")

# T2-15: user_b GET user_a's metrics -> 200 but empty list
s, data = _req("GET", OBSERVABILITY, f"/metrics/{fake_dep_id}", uid_b)
empty = isinstance(data, list) and len(data) == 0
ok15 = s == 200 and empty
results.append(("T2-15 non-owner GET metrics (empty)", ok15, s, 200))
print(f"  {'PASS' if ok15 else 'FAIL'} T2-15 non-owner GET metrics (status={s}, empty={empty})")

# T2-16: admin GET any metrics -> 200 with data
s, data = _req("GET", OBSERVABILITY, f"/metrics/{fake_dep_id}", admin_id)
has_data = isinstance(data, list) and len(data) > 0
ok16 = s == 200 and has_data
results.append(("T2-16 admin GET metrics", ok16, s, 200))
print(f"  {'PASS' if ok16 else 'FAIL'} T2-16 admin GET metrics (status={s}, has_data={has_data})")

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

print(f"\n{'=' * 50}")
passed = sum(1 for _, ok, _, _ in results if ok)
total = len(results)
print(f"Phase 2 Ownership: {passed}/{total} passed")

if passed < total:
    print("\nFailed tests:")
    for name, ok, actual, expected in results:
        if not ok:
            print(f"  FAIL {name}: got {actual}, expected {expected}")

sys.exit(0 if passed == total else 1)
