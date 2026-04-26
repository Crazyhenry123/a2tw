"""Phase 7: Mandatory guardrail enforcement.

Tests: guardrail binding endpoints, readiness check with mandatory guardrails.

Run:
    python tests/rbac/test_phase7_mandatory_guardrails.py

Requires: identity, core_domain, guardrail services running.
         Migration 002_guardrail_bindings.sql applied.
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
GUARDRAIL = os.getenv("A2TW_GUARDRAIL_URL", "http://localhost:8006/api/v1")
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
        "email": f"phase7-{tag}-{uuid.uuid4().hex[:6]}@test.com",
        "display_name": f"Phase7 {tag}",
        "department": "Engineering", "job_title": "Engineer",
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

print("=== Phase 7 Setup ===")
uid = _login("user")
# Clean up any previous mandatory guardrails
_sql("UPDATE guardrails.guardrail_configs SET is_mandatory = FALSE")
_sql("DELETE FROM guardrails.agent_guardrail_bindings")
subprocess.run(["redis-cli", "FLUSHALL"], capture_output=True)

# Create agent, mob, workspace
s, agent = _req("POST", CORE, "/agents", uid, {
    "name": "gr-test-agent", "role_type": "custom",
    "model_id": "anthropic.claude-sonnet-4-6-v1",
})
assert s == 201, f"agent create failed: {agent}"
agent_id = agent["id"]

s, mob = _req("POST", CORE, "/mobs", uid, {
    "name": "gr-test-mob", "topology_type": "parallel",
    "agent_ids": [agent_id],
})
assert s == 201

# Need 2 agents for readiness check 2 to pass
s, agent2 = _req("POST", CORE, "/agents", uid, {
    "name": "gr-test-agent2", "role_type": "custom",
    "model_id": "anthropic.claude-sonnet-4-6-v1",
})
assert s == 201
agent2_id = agent2["id"]
_req("POST", CORE, f"/mobs/{mob['id']}/members", uid, {"agent_id": agent2_id})

# Bind skills to agents for readiness check 3
skill_id = str(uuid.uuid4())
_sql(f"INSERT INTO skills.skills (id, name, skill_type, source, owner_id, status) VALUES ('{skill_id}', 'test-skill', 'tool_invocation', 'system', '{uid}', 'published')")
_req("PUT", CORE, f"/agents/{agent_id}/skills", uid, {"skill_ids": [skill_id]})
_req("PUT", CORE, f"/agents/{agent2_id}/skills", uid, {"skill_ids": [skill_id]})

s, ws = _req("POST", CORE, "/workspaces", uid, {
    "name": "gr-test-ws", "business_scenario": "guardrail test",
})
assert s == 201
ws_id = ws["id"]
_req("POST", CORE, f"/workspaces/{ws_id}/mobs", uid, {"mob_id": mob["id"]})

print(f"  user={uid}, agent={agent_id}, agent2={agent2_id}, mob={mob['id']}, workspace={ws_id}")

# ---------------------------------------------------------------------------
# GUARDRAIL BINDING ENDPOINTS
# ---------------------------------------------------------------------------

print("\n=== Guardrail Binding Endpoints ===")

# Create a guardrail
s, gr = _req("POST", GUARDRAIL, "/guardrails", uid, {
    "name": "test-guardrail", "scope_type": "input",
    "rules": {"block_pii": True}, "is_mandatory": False,
})
assert s == 201
gr_id = gr["id"]

# T7-01: bind guardrail to agent
s, _ = _req("PUT", GUARDRAIL, f"/guardrails/{gr_id}/agents/{agent_id}", uid)
T("T7-01 bind guardrail to agent", s, 200)

# T7-02: list agent guardrails
s, data = _req("GET", GUARDRAIL, f"/guardrails/agents/{agent_id}/guardrails", uid)
T("T7-02 list agent guardrails", s, 200)
if s == 200:
    T_bool("T7-03 binding appears in list", any(g["guardrail_id"] == gr_id for g in data))
else:
    T_bool("T7-03 binding appears in list", False)

# T7-04: unbind guardrail from agent
s, _ = _req("DELETE", GUARDRAIL, f"/guardrails/{gr_id}/agents/{agent_id}", uid)
T("T7-04 unbind guardrail from agent", s, 200)

# ---------------------------------------------------------------------------
# READINESS CHECK: NO MANDATORY GUARDRAILS
# ---------------------------------------------------------------------------

print("\n=== Readiness Without Mandatory Guardrails ===")

s, readiness = _req("GET", CORE, f"/workspaces/{ws_id}/readiness", uid)
T("T7-05 readiness check", s, 200)
if s == 200:
    T_bool("T7-06 guardrails_set=true (no mandatory)", readiness["checks"].get("guardrails_set") is True)
else:
    T_bool("T7-06 guardrails_set=true (no mandatory)", False)

# ---------------------------------------------------------------------------
# READINESS CHECK: WITH MANDATORY GUARDRAILS
# ---------------------------------------------------------------------------

print("\n=== Readiness With Mandatory Guardrails ===")

# Create a mandatory guardrail
s, mgr = _req("POST", GUARDRAIL, "/guardrails", ADMIN_ID, {
    "name": "mandatory-safety", "scope_type": "input",
    "rules": {"block_harmful": True}, "is_mandatory": True,
})
assert s == 201, f"mandatory guardrail create failed: {mgr}"
mgr_id = mgr["id"]

# T7-07: readiness fails without binding
s, readiness = _req("GET", CORE, f"/workspaces/{ws_id}/readiness", uid)
T("T7-07 readiness check (mandatory unbound)", s, 200)
if s == 200:
    T_bool("T7-08 guardrails_set=false (mandatory unbound)", readiness["checks"].get("guardrails_set") is False)
    T_bool("T7-09 missing includes guardrail info", len(readiness.get("missing", [])) > 0)
else:
    T_bool("T7-08 guardrails_set=false (mandatory unbound)", False)
    T_bool("T7-09 missing includes guardrail info", False)

# T7-10: bind mandatory to agent1 only (still fails)
_req("PUT", GUARDRAIL, f"/guardrails/{mgr_id}/agents/{agent_id}", uid)
s, readiness = _req("GET", CORE, f"/workspaces/{ws_id}/readiness", uid)
if s == 200:
    T_bool("T7-10 guardrails_set=false (only 1 of 2 agents)", readiness["checks"].get("guardrails_set") is False)
else:
    T_bool("T7-10 guardrails_set=false (only 1 of 2 agents)", False)

# T7-11: bind to agent2 as well (now passes)
_req("PUT", GUARDRAIL, f"/guardrails/{mgr_id}/agents/{agent2_id}", uid)
s, readiness = _req("GET", CORE, f"/workspaces/{ws_id}/readiness", uid)
if s == 200:
    T_bool("T7-11 guardrails_set=true (all agents bound)", readiness["checks"].get("guardrails_set") is True)
else:
    T_bool("T7-11 guardrails_set=true (all agents bound)", False)

# ---------------------------------------------------------------------------
# Cleanup
# ---------------------------------------------------------------------------
_sql(f"UPDATE guardrails.guardrail_configs SET is_mandatory = FALSE WHERE id = '{mgr_id}'")

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

print(f"\n{'=' * 50}")
passed = sum(1 for _, ok, _, _ in results if ok)
total = len(results)
print(f"Phase 7 Mandatory Guardrails: {passed}/{total} passed")

if passed < total:
    print("\nFailed tests:")
    for name, ok, actual, expected in results:
        if not ok:
            print(f"  FAIL {name}: got {actual}, expected {expected}")

sys.exit(0 if passed == total else 1)
