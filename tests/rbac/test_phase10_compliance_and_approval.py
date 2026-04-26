"""Phase 10: Compliance score computation + two-tier skill approval.

Run:
    python tests/rbac/test_phase10_compliance_and_approval.py

Requires: identity, core_domain, audit_governance services running.
         Migrations 002 (guardrail bindings) and 005 (skill approval scope) applied.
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
        "email": f"phase10-{tag}-{uuid.uuid4().hex[:6]}@test.com",
        "display_name": f"Phase10 {tag}",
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

print("=== Phase 10 Setup ===")
tag = uuid.uuid4().hex[:6]
uid = _login(f"user-{tag}")
dept_admin_uid = _login(f"da-{tag}")
_req("PATCH", IDENTITY, f"/admin/users/{dept_admin_uid}/role", ADMIN_ID, {"role_id": DEPT_ADMIN_ROLE_ID})
subprocess.run(["redis-cli", "FLUSHALL"], capture_output=True)

# Create some agents for the user
s, a1 = _req("POST", CORE, "/agents", uid, {
    "name": "comp-agent-1", "role_type": "custom",
    "model_id": "anthropic.claude-sonnet-4-6-v1",
})
assert s == 201
s, a2 = _req("POST", CORE, "/agents", uid, {
    "name": "comp-agent-2", "role_type": "custom",
    "model_id": "anthropic.claude-sonnet-4-6-v1",
})
assert s == 201

print(f"  user={uid}, agents={a1['id']}, {a2['id']}")
print(f"  dept_admin={dept_admin_uid}")

# =====================================================
# PART A: COMPLIANCE SCORES
# =====================================================

print("\n=== Compliance Score Computation ===")

# T10-01: compute score
s, score = _req("POST", AUDIT, f"/compliance/compute/{uid}", ADMIN_ID)
T("T10-01 compute compliance score", s, 200)

if s == 200:
    # T10-02: has all fields
    T_bool("T10-02 has overall_score", "overall_score" in score)
    T_bool("T10-03 has harness_completeness", "harness_completeness" in score)
    T_bool("T10-04 has label", "label" in score)
    T_bool("T10-05 label is valid", score.get("label") in ("excellent", "good", "needs_improvement", "high_risk"))

    # T10-06: harness_completeness should be 0 (no harness configured beyond defaults)
    T_bool("T10-06 harness_completeness=0 (default harness)", score.get("harness_completeness") == 0.0)
else:
    for i in range(2, 7):
        T_bool(f"T10-0{i} (skipped - compute failed)", False)

# T10-07: GET score
s, fetched = _req("GET", AUDIT, f"/compliance/scores/{uid}", ADMIN_ID)
T("T10-07 GET compliance score", s, 200)

# T10-08: non-admin cannot compute
s, _ = _req("POST", AUDIT, f"/compliance/compute/{uid}", uid)
T("T10-08 non-admin cannot compute", s, 403)

# T10-09: user can see own score
s, _ = _req("GET", AUDIT, f"/compliance/scores/{uid}", uid)
T("T10-09 user GET own score", s, 200)

# T10-10: admin list all scores
s, _ = _req("GET", AUDIT, "/compliance/scores", ADMIN_ID)
T("T10-10 admin list scores", s, 200)

# =====================================================
# PART B: TWO-TIER SKILL APPROVAL
# =====================================================

print("\n=== Two-Tier Skill Approval ===")

# Create a skill and submit for approval
s, skill = _req("POST", CORE, "/skills", uid, {
    "name": f"phase10-skill-{tag}",
    "skill_type": "tool_invocation",
    "source": "user",
})
assert s == 201, f"skill create failed: {skill}"
skill_id = skill["id"]

s, _ = _req("POST", CORE, f"/skills/{skill_id}/submit", uid)
assert s == 200, "skill submit failed"

# T10-11: dept_admin approves -> department scope
s, approved = _req("POST", CORE, f"/skills/{skill_id}/approve", dept_admin_uid)
T("T10-11 dept_admin approve skill", s, 200)

# T10-12: check approval_scope in DB
scope = _sql(f"SELECT approval_scope FROM skills.skill_approvals WHERE skill_id = '{skill_id}' AND status = 'approved'")
T_bool("T10-12 approval_scope=department", scope == "department")

# T10-13: check approved_for_department
dept = _sql(f"SELECT approved_for_department FROM skills.skill_approvals WHERE skill_id = '{skill_id}' AND status = 'approved'")
T_bool("T10-13 approved_for_department=Engineering", dept == "Engineering")

# Create another skill for global admin approval
s, skill2 = _req("POST", CORE, "/skills", uid, {
    "name": f"phase10-skill2-{tag}",
    "skill_type": "tool_invocation",
    "source": "user",
})
assert s == 201
skill2_id = skill2["id"]
_req("POST", CORE, f"/skills/{skill2_id}/submit", uid)

# T10-14: global admin approves -> platform scope
s, _ = _req("POST", CORE, f"/skills/{skill2_id}/approve", ADMIN_ID)
T("T10-14 global admin approve skill", s, 200)

scope2 = _sql(f"SELECT approval_scope FROM skills.skill_approvals WHERE skill_id = '{skill2_id}' AND status = 'approved'")
T_bool("T10-15 approval_scope=platform", scope2 == "platform")

dept2 = _sql(f"SELECT approved_for_department FROM skills.skill_approvals WHERE skill_id = '{skill2_id}' AND status = 'approved'")
T_bool("T10-16 approved_for_department=NULL (platform)", dept2 == "" or dept2 is None)

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

print(f"\n{'=' * 50}")
passed = sum(1 for _, ok, _, _ in results if ok)
total = len(results)
print(f"Phase 10 Compliance & Approval: {passed}/{total} passed")

if passed < total:
    print("\nFailed tests:")
    for name, ok, actual, expected in results:
        if not ok:
            print(f"  FAIL {name}: got {actual}, expected {expected}")

sys.exit(0 if passed == total else 1)
