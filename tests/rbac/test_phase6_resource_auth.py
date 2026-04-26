"""Phase 6: Two-tier resource authorization enforcement.

Tests: authorized_resources + department_resource_selections check on
       skill binding and model selection.

Run:
    python tests/rbac/test_phase6_resource_auth.py

Requires: identity + core_domain services running.
"""

from __future__ import annotations

import json
import os
import subprocess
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


def _login(tag, department="Engineering"):
    _, data = _req("POST", IDENTITY, "/auth/dev-login", body={
        "email": f"phase6-{tag}-{uuid.uuid4().hex[:6]}@test.com",
        "display_name": f"Phase6 {tag}",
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

print("=== Phase 6 Setup ===")
tag = uuid.uuid4().hex[:6]

eng_uid = _login(f"eng-{tag}", department="Engineering")
fin_uid = _login(f"fin-{tag}", department="Finance")
print(f"  eng_user={eng_uid} (Engineering)")
print(f"  fin_user={fin_uid} (Finance)")

# Clean slate: remove any existing authorized resources for test resource types
_sql("DELETE FROM governance.department_resource_selections WHERE resource_type IN ('skill', 'model')")
_sql("DELETE FROM governance.authorized_resources WHERE resource_type IN ('skill', 'model')")
subprocess.run(["redis-cli", "FLUSHALL"], capture_output=True)

# Create fake skill IDs for testing
skill_a = str(uuid.uuid4())
skill_b = str(uuid.uuid4())
model_x = "bedrock-model-authorized"
model_y = "bedrock-model-unauthorized"

# ---------------------------------------------------------------------------
# EMPTY CATALOG — NO RESTRICTIONS
# ---------------------------------------------------------------------------

print("\n=== Empty Catalog (Graceful Fallback) ===")

# With no catalog entries, any model/skill should be allowed
s, agent = _req("POST", CORE, "/agents", eng_uid, {
    "name": "no-catalog-agent", "role_type": "custom",
    "model_id": "any-model-works",
})
T("T6-01 create agent with any model (empty catalog)", s, 201)

s, _ = _req("PUT", CORE, f"/agents/{agent['id']}/skills", eng_uid, {"skill_ids": [skill_a]})
T("T6-02 bind any skill (empty catalog)", s, 200)

# ---------------------------------------------------------------------------
# POPULATE CATALOG
# ---------------------------------------------------------------------------

print("\n=== Populate Catalog ===")

# Admin adds skill_a and model_x to authorized_resources
_sql(f"INSERT INTO governance.authorized_resources (resource_type, resource_id, resource_name, authorized_by, status) VALUES ('skill', '{skill_a}', 'Skill A', '{ADMIN_ID}', 'active')")
_sql(f"INSERT INTO governance.authorized_resources (resource_type, resource_id, resource_name, authorized_by, status) VALUES ('model', '{model_x}', 'Model X', '{ADMIN_ID}', 'active')")
print(f"  Added skill_a={skill_a} and model_x={model_x} to catalog")

# Push to Engineering department only
_sql(f"INSERT INTO governance.department_resource_selections (department, resource_type, resource_id, selected_by) VALUES ('Engineering', 'skill', '{skill_a}', '{ADMIN_ID}')")
_sql(f"INSERT INTO governance.department_resource_selections (department, resource_type, resource_id, selected_by) VALUES ('Engineering', 'model', '{model_x}', '{ADMIN_ID}')")
print(f"  Pushed to Engineering department")

# ---------------------------------------------------------------------------
# AUTHORIZED SKILL BINDING
# ---------------------------------------------------------------------------

print("\n=== Authorized Skill Binding ===")

# Create agents for testing
s, eng_agent = _req("POST", CORE, "/agents", eng_uid, {
    "name": "eng-auth-agent", "role_type": "custom", "model_id": model_x,
})
T("T6-03 Eng create agent with authorized model", s, 201)

# Engineering user bind authorized skill -> 200
s, _ = _req("PUT", CORE, f"/agents/{eng_agent['id']}/skills", eng_uid, {"skill_ids": [skill_a]})
T("T6-04 Eng bind authorized skill", s, 200)

# Engineering user bind unauthorized skill (skill_b not in catalog) -> 403
s, _ = _req("PUT", CORE, f"/agents/{eng_agent['id']}/skills", eng_uid, {"skill_ids": [skill_b]})
T("T6-05 Eng bind unauthorized skill", s, 403)

# Finance user create agent with authorized model (not pushed to Finance) -> 403
s, _ = _req("POST", CORE, "/agents", fin_uid, {
    "name": "fin-blocked-agent", "role_type": "custom", "model_id": model_x,
})
T("T6-06 Fin create with model not pushed to dept", s, 403)

# Finance user create agent with unauthorized model -> 403
s, _ = _req("POST", CORE, "/agents", fin_uid, {
    "name": "fin-bad-model", "role_type": "custom", "model_id": model_y,
})
T("T6-07 Fin create with unauthorized model", s, 403)

# ---------------------------------------------------------------------------
# ADMIN BYPASS
# ---------------------------------------------------------------------------

print("\n=== Admin Bypass ===")
s, _ = _req("POST", CORE, "/agents", ADMIN_ID, {
    "name": "admin-any-model", "role_type": "custom", "model_id": model_y,
})
T("T6-08 Admin create with any model (bypass)", s, 201)

# ---------------------------------------------------------------------------
# REVOKE
# ---------------------------------------------------------------------------

print("\n=== Revoke Resource ===")
_sql(f"UPDATE governance.authorized_resources SET status = 'suspended' WHERE resource_id = '{skill_a}'")

s, _ = _req("PUT", CORE, f"/agents/{eng_agent['id']}/skills", eng_uid, {"skill_ids": [skill_a]})
T("T6-09 Eng bind suspended skill (revoked)", s, 403)

# Cleanup: remove all test catalog entries so other tests aren't affected
_sql("DELETE FROM governance.department_resource_selections WHERE resource_type IN ('skill', 'model')")
_sql("DELETE FROM governance.authorized_resources WHERE resource_type IN ('skill', 'model')")

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

print(f"\n{'=' * 50}")
passed = sum(1 for _, ok, _, _ in results if ok)
total = len(results)
print(f"Phase 6 Resource Auth: {passed}/{total} passed")

if passed < total:
    print("\nFailed tests:")
    for name, ok, actual, expected in results:
        if not ok:
            print(f"  FAIL {name}: got {actual}, expected {expected}")

sys.exit(0 if passed == total else 1)
