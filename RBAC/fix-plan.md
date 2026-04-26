# RBAC Security Hardening — Fix Plan

## Context

After auditing 88 RBAC user stories against the actual Agent2TheWorld implementation, 15 findings were identified across CRITICAL (5), HIGH (5), and MEDIUM (5) severity. The most urgent issues are security holes (any user can read/modify any resource by ID), missing enforcement of governance configurations (quotas, throttles, resource authorization all stored but never checked), and mock audit logging. This plan fixes all 15 findings across 10 phases, each shippable as one PR.

**Total scope**: ~3,400 lines across ~55 files (backend + frontend), 5 migration SQL files, 10 test scripts (177 cases)

---

## Phase 1: Ownership Verification — Core Domain (C1 partial)

**PR**: `fix(rbac): add ownership verification to GET and sub-resource endpoints`
**~250 lines | Risk: Medium**

### Problem
GET endpoints and sub-resource operations (bind_skills, add_member, assign_mob) have no `user_id` check. Any authenticated user can access any resource by UUID.

### Changes

**NEW** `packages/a2tw_common/a2tw_common/ownership.py` (~40 lines)
- `verify_ownership(session, table, resource_id, user_id, role_level)` — returns True or raises 403/404. Admin (level ≤ 1) bypasses ownership.

**MODIFY** `services/core_domain/app/services/agent_service.py`
- `get_agent(agent_id)` → add `user_id, role_level` params; add `AND user_id = :uid` when level > 1 (~15 lines)
- `bind_skills(agent_id, skill_ids)` → add ownership check before DELETE+INSERT (~15 lines)
- `update_harness(agent_id, harness)` → add ownership check before UPSERT (~10 lines)

**MODIFY** `services/core_domain/app/services/mob_service.py`
- `get_mob` → add user_id/role_level filter (~15 lines)
- `add_member`, `remove_member` → verify MOB ownership before mutation (~20 lines)

**MODIFY** `services/core_domain/app/services/workspace_service.py`
- `get_workspace` → add user_id/role_level filter (~15 lines)
- `assign_mob`, `remove_mob` → verify workspace ownership before mutation (~20 lines)

**MODIFY** routers to pass `user["id"], user["role_level"]` to all above service calls:
- `services/core_domain/app/routers/agents.py` (lines 43, 82, 96)
- `services/core_domain/app/routers/mobs.py` (lines 42, 81, 96)
- `services/core_domain/app/routers/workspaces.py` (lines 43, 82, 91, 102)

### Frontend Changes

**MODIFY** `frontend/packages/api-client/src/client.ts` (~15 lines)
- Add global 403 handler: show notification "Access denied" (do NOT redirect)
- Add global 429 handler: show notification "Quota exceeded: {detail}" with retry hint
- Currently only handles 401 (line 35-36); add 403 + 429 in the response interceptor

This is a **foundational change** — all subsequent phases benefit from clean error UX for forbidden/quota responses.

### Test Script

**NEW** `tests/test_phase1_ownership_core_domain.py` (~200 lines)

```python
"""Phase 1: Ownership verification for core_domain GET + sub-resource endpoints.

Setup: Create 3 users (user_A, user_B, admin) via dev-login.
       user_A creates resources. user_B tries to access them.
       admin should bypass ownership.

Run: python tests/test_phase1_ownership_core_domain.py
Requires: identity + core_domain services running, DB initialized.
"""
import json, urllib.request, uuid, sys

BASE = "http://localhost:8001/api/v1"  # core_domain
IDENTITY = "http://localhost:8000/api/v1"  # identity

def _req(method, base, path, user_id=None, body=None, expect=200):
    headers = {"Content-Type": "application/json"}
    if user_id:
        headers["X-Dev-User-Id"] = user_id
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(f"{base}{path}", data=data, headers=headers, method=method)
    try:
        resp = urllib.request.urlopen(req, timeout=10)
        return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read()) if e.read() else {}

results = []
def T(name, actual_status, expected_status):
    ok = actual_status == expected_status
    results.append((name, ok, actual_status, expected_status))
    print(f"  {'PASS' if ok else 'FAIL'} {name} (got {actual_status}, expected {expected_status})")

# --- Setup: create 3 users ---
_, user_a = _req("POST", IDENTITY, "/auth/dev-login", body={
    "email": f"phase1-a-{uuid.uuid4().hex[:6]}@test.com",
    "display_name": "User A", "department": "Engineering", "job_title": "Engineer"})
_, user_b = _req("POST", IDENTITY, "/auth/dev-login", body={
    "email": f"phase1-b-{uuid.uuid4().hex[:6]}@test.com",
    "display_name": "User B", "department": "Engineering", "job_title": "Engineer"})
uid_a, uid_b = user_a["user_id"], user_b["user_id"]
# admin_id is the seeded superadmin
admin_id = "00000000-0000-0000-0000-000000000001"  # from seed data

# --- AGENTS ---
print("\n=== Agent Ownership ===")
# user_a creates agent
s, agent = _req("POST", BASE, "/agents", uid_a, {"name": "A-agent", "role_type": "custom", "model_id": "anthropic.claude-3-sonnet"})
agent_id = agent["id"]

# T1: user_a GET own agent → 200
s, _ = _req("GET", BASE, f"/agents/{agent_id}", uid_a)
T("T1-01 owner GET agent", s, 200)

# T2: user_b GET user_a's agent → 403
s, _ = _req("GET", BASE, f"/agents/{agent_id}", uid_b)
T("T1-02 non-owner GET agent", s, 403)

# T3: admin GET user_a's agent → 200
s, _ = _req("GET", BASE, f"/agents/{agent_id}", admin_id)
T("T1-03 admin GET agent", s, 200)

# T4: user_b bind_skills on user_a's agent → 403
s, _ = _req("PUT", BASE, f"/agents/{agent_id}/skills", uid_b, {"skill_ids": []})
T("T1-04 non-owner bind_skills", s, 403)

# T5: user_a bind_skills on own agent → 200
s, _ = _req("PUT", BASE, f"/agents/{agent_id}/skills", uid_a, {"skill_ids": []})
T("T1-05 owner bind_skills", s, 200)

# T6: user_b update_harness on user_a's agent → 403
s, _ = _req("PUT", BASE, f"/agents/{agent_id}/harness", uid_b, {"timeout": {"max_ms": 5000}})
T("T1-06 non-owner update_harness", s, 403)

# --- MOBS ---
print("\n=== MOB Ownership ===")
s, mob = _req("POST", BASE, "/mobs", uid_a, {"name": "A-mob", "topology_type": "parallel"})
mob_id = mob["id"]

# T7: user_b GET user_a's mob → 403
s, _ = _req("GET", BASE, f"/mobs/{mob_id}", uid_b)
T("T1-07 non-owner GET mob", s, 403)

# T8: user_b add_member to user_a's mob → 403
s, _ = _req("POST", BASE, f"/mobs/{mob_id}/members", uid_b, {"agent_id": agent_id})
T("T1-08 non-owner add_member", s, 403)

# T9: user_a add_member to own mob → 200
s, _ = _req("POST", BASE, f"/mobs/{mob_id}/members", uid_a, {"agent_id": agent_id})
T("T1-09 owner add_member", s, 200)

# T10: user_b remove_member from user_a's mob → 403
s, _ = _req("DELETE", BASE, f"/mobs/{mob_id}/members/{agent_id}", uid_b)
T("T1-10 non-owner remove_member", s, 403)

# --- WORKSPACES ---
print("\n=== Workspace Ownership ===")
s, ws = _req("POST", BASE, "/workspaces", uid_a, {"name": "A-ws", "business_scenario": "test"})
ws_id = ws["id"]

# T11: user_b GET user_a's workspace → 403
s, _ = _req("GET", BASE, f"/workspaces/{ws_id}", uid_b)
T("T1-11 non-owner GET workspace", s, 403)

# T12: user_b assign_mob to user_a's workspace → 403
s, _ = _req("POST", BASE, f"/workspaces/{ws_id}/mobs", uid_b, {"mob_id": mob_id})
T("T1-12 non-owner assign_mob", s, 403)

# T13: user_a assign_mob to own workspace → 200
s, _ = _req("POST", BASE, f"/workspaces/{ws_id}/mobs", uid_a, {"mob_id": mob_id})
T("T1-13 owner assign_mob", s, 200)

# T14: user_b check readiness on user_a's workspace → 403
s, _ = _req("GET", BASE, f"/workspaces/{ws_id}/readiness", uid_b)
T("T1-14 non-owner readiness", s, 403)

# T15: existing update still works (regression)
s, _ = _req("PATCH", BASE, f"/agents/{agent_id}", uid_a, {"name": "A-agent-updated"})
T("T1-15 owner update agent (regression)", s, 200)

# T16: existing delete still works (regression)
s2, agent2 = _req("POST", BASE, "/agents", uid_a, {"name": "A-agent2", "role_type": "custom", "model_id": "anthropic.claude-3-sonnet"})
s, _ = _req("DELETE", BASE, f"/agents/{agent2['id']}", uid_a)
T("T1-16 owner delete agent (regression)", s, 200)

# --- Summary ---
passed = sum(1 for _, ok, _, _ in results if ok)
print(f"\n{'='*40}\nPhase 1: {passed}/{len(results)} passed")
sys.exit(0 if passed == len(results) else 1)
```

---

## Phase 2: Ownership Verification — Guardrail, Generator, Observability, Deployment (C1 complete)

**PR**: `fix(rbac): add ownership verification to guardrail, generator, observability, deployment`
**~200 lines | Risk: Medium**

### Changes

**MODIFY** `services/guardrail/app/services/guardrail_service.py`
- `get_guardrail`, `update_guardrail`, `delete_guardrail` → add `AND owner_id = :uid` for level > 1 (~40 lines)

**MODIFY** `services/guardrail/app/routers/guardrails.py` — pass user context (~15 lines)

**MODIFY** `services/system_generator/app/routers/proposals.py`
- `get_proposal`, `confirm_proposal` → JOIN through generation_sessions to verify user_id (~40 lines)

**MODIFY** `services/observability/app/services/metric_aggregator.py`
- Add user_id to in-memory store, filter by user_id for non-admins (~40 lines)

**MODIFY** `services/deployment/app/routers/deployments.py`
- `get_deployment` → verify user_id on the record (~10 lines)

### Test Script

**NEW** `tests/test_phase2_ownership_other_services.py` (~150 lines)

```python
"""Phase 2: Ownership for guardrail, generator, observability, deployment.

Setup: user_A creates guardrails; user_B tries to access/modify them.
"""
# --- GUARDRAILS ---
# T2-01: user_a create guardrail → 200
# T2-02: user_b GET user_a's guardrail → 403
# T2-03: admin GET user_a's guardrail → 200
# T2-04: user_b PATCH user_a's guardrail → 403
# T2-05: user_b DELETE user_a's guardrail → 403
# T2-06: user_a DELETE own guardrail → 200

# --- PROPOSALS (requires generation session) ---
# T2-07: user_a creates session + proposal in workspace
# T2-08: user_b GET user_a's proposal → 403
# T2-09: user_b POST confirm user_a's proposal → 403
# T2-10: admin GET user_a's proposal → 200

# --- DEPLOYMENTS ---
# T2-11: user_a triggers build → 200
# T2-12: user_b GET user_a's deployment → 403
# T2-13: user_a GET own deployment → 200

# --- METRICS ---
# T2-14: user_a ingests metrics → 200
# T2-15: user_b GET user_a's deployment metrics → 403
# T2-16: admin GET any deployment metrics → 200
```

Same `_req()` helper pattern as Phase 1. Total: 16 test cases.

---

## Phase 3: AuthorizationService Fix + Permission Checks (H4, M1)

**PR**: `fix(rbac): enforce permission checks for dept_admin and readonly roles`
**~200 lines | Risk: High (changes auth logic for all dept_admin users)**

### Problem
AuthorizationService auto-allows all dept_admin (level 1) actions without checking their permissions JSONB. Readonly role (level 3) can perform write operations because core_domain only checks authentication, not permissions.

### Changes

**MODIFY** `services/identity/app/services/authorization_service.py`
- Remove auto-allow for level 1 (line ~74). Instead check permissions JSONB same as level 2. Only level 0 gets wildcard. (~15 lines)

**NEW** `packages/a2tw_common/a2tw_common/permissions.py` (~35 lines)
- `has_permission(user, resource, action)` — checks permissions array for `resource:action` or `resource:*` or `*:*`
- `require_permission(resource, action)` — FastAPI dependency factory

**MODIFY** all write endpoints to check permissions before executing:
- `services/core_domain/app/routers/agents.py` — agents:create/update/delete (~15 lines)
- `services/core_domain/app/routers/mobs.py` — mobs:create/update/delete (~15 lines)
- `services/core_domain/app/routers/workspaces.py` — workspaces:create/update/delete (~15 lines)
- `services/guardrail/app/routers/guardrails.py` — guardrails:manage (~10 lines)
- `services/deployment/app/routers/deployments.py` — deployments:manage (~5 lines)
- `services/system_generator/app/routers/proposals.py` — generator:create (~5 lines)

### Verification
- Readonly user (level 3, perms: `[agents:read, skills:read, mobs:read, workspaces:read]`) → can GET, cannot POST/PATCH/DELETE
- Dept_admin with `agents:*` → can CRUD agents; without `deployments:manage` → cannot deploy
- Superadmin → all allowed (unchanged)

### Risk Mitigation
Seed data gives dept_admin `["agents:*","skills:*","mobs:*","workspaces:*","credentials:manage","resources:scan","generator:create","deployments:manage","guardrails:manage","admin:users:manage"]` — covers all current operations. No breakage expected.

### Frontend Changes

**NEW** `frontend/packages/user-portal/src/hooks/usePermission.ts` (~25 lines)
```typescript
export function usePermission(resource: string, action: string): boolean {
  const { user } = useAuthStore();
  if (!user) return false;
  if (user.role_level === 0) return true;  // superadmin
  const perms: string[] = user.permissions || [];
  return perms.includes(`${resource}:${action}`)
      || perms.includes(`${resource}:*`)
      || perms.includes('*:*');
}
```

**MODIFY** `frontend/packages/user-portal/src/features/assistants/AssistantsPage.tsx`
- Wrap "Create Assistant" button: `{hasPermission("agents", "create") && <Button>...`

**MODIFY** `frontend/packages/user-portal/src/features/assistants/AgentDetailPage.tsx`
- Hide "Edit", "Delete", skill binding, harness edit buttons for readonly users

**MODIFY** `frontend/packages/user-portal/src/features/workspaces/WorkspaceDetailPage.tsx`
- Hide "Assign MOB", "Create", "Delete" buttons for readonly

**MODIFY** `frontend/packages/user-portal/src/features/guardrails/GuardrailsPage.tsx`
- Hide "Create Guardrail" button for readonly

**MODIFY** `frontend/packages/user-portal/src/app/store.ts`
- Ensure `permissions` array is stored from login response (currently stores role_level; also need permissions from the backend dev-login response)

~60 lines across 6 files.

### Test Script

**NEW** `tests/test_phase3_permissions.py` (~250 lines)

```python
"""Phase 3: Permission enforcement for dept_admin and readonly roles.

Setup: Create 4 users via dev-login + SQL role assignment:
  - superadmin (level 0, perms: ["*:*"])
  - dept_admin (level 1, perms: ["agents:*","skills:*","mobs:*","workspaces:*",...])
  - regular user (level 2, perms: ["agents:create","agents:read",...])
  - readonly user (level 3, perms: ["agents:read","skills:read","mobs:read","workspaces:read"])

Requires: identity + core_domain running, roles seeded.
"""
# --- READONLY USER CANNOT WRITE ---
# T3-01: readonly POST /agents → 403
# T3-02: readonly GET /agents → 200
# T3-03: readonly PATCH /agents/{id} → 403
# T3-04: readonly DELETE /agents/{id} → 403
# T3-05: readonly POST /mobs → 403
# T3-06: readonly GET /mobs → 200
# T3-07: readonly POST /workspaces → 403
# T3-08: readonly GET /workspaces → 200
# T3-09: readonly POST /guardrails → 403

# --- DEPT_ADMIN WITH PERMISSIONS ---
# T3-10: dept_admin POST /agents → 200 (has agents:*)
# T3-11: dept_admin PATCH /agents/{id} → 200
# T3-12: dept_admin DELETE /agents/{id} → 200

# --- DEPT_ADMIN WITHOUT SPECIFIC PERMISSION ---
# (create a custom dept_admin role missing "deployments:manage")
# T3-13: custom_dept_admin POST /deployments/build → 403
# T3-14: custom_dept_admin POST /agents → 200 (still has agents:*)

# --- SUPERADMIN UNCHANGED ---
# T3-15: superadmin POST /agents → 200
# T3-16: superadmin POST /deployments/build → 200

# --- REGULAR USER ---
# T3-17: regular user POST /agents → 200 (has agents:create)
# T3-18: regular user GET /agents → 200 (has agents:read)

# --- REGRESSION: existing admin flows still work ---
# T3-19: dept_admin approve skill → 200
# T3-20: dept_admin list dept users → 200
```

**Helper for role assignment** (needed since dev-login creates users as "user" role):
```python
def assign_role(admin_id, target_user_id, role_id):
    """Assign role via PATCH /admin/users/{id}/role as admin."""
    return _req("PATCH", IDENTITY, f"/admin/users/{target_user_id}/role",
                admin_id, {"role_id": role_id})
```

Total: 20 test cases.

---

## Phase 4: Audit Events Infrastructure (C5)

**PR**: `feat(audit): create audit_events table and logging utility`
**~350 lines | Risk: Low (additive)**

### Changes

**NEW** `scripts/migrations/001_audit_events.sql`
```sql
CREATE TABLE governance.audit_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_id UUID NOT NULL, actor_email VARCHAR(320), actor_role VARCHAR(120),
    action VARCHAR(200) NOT NULL, resource_type VARCHAR(100) NOT NULL,
    resource_id VARCHAR(256), department VARCHAR(200),
    details JSONB NOT NULL DEFAULT '{}', ip_address VARCHAR(45),
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Indexes on actor_id, action, resource_type+resource_id, department, occurred_at
```

**MODIFY** `scripts/init-schemas.sql` — add audit_events table in governance section (~25 lines)

**NEW** `packages/a2tw_common/a2tw_common/audit.py` (~50 lines)
- `AuditLogger(session)` with `log(user, action, resource_type, resource_id, details, request)` — INSERT into governance.audit_events. Fire-and-forget (errors logged, not raised).

**MODIFY** `services/audit_governance/app/services/audit_query.py` — replace 5 hardcoded mock events with real SQL query against governance.audit_events (~60 lines)

**MODIFY** `services/audit_governance/app/routers/audit.py` — add query params, require_admin (~30 lines)

**MODIFY** all state-changing routers to call `AuditLogger.log()` after successful operations:
- `services/core_domain/app/routers/agents.py` — create/update/delete/bind_skills/update_harness
- `services/core_domain/app/routers/mobs.py` — create/update/delete/add_member/remove_member
- `services/core_domain/app/routers/workspaces.py` — create/update/delete/assign_mob/remove_mob
- `services/guardrail/app/routers/guardrails.py` — create/update/delete
- `services/deployment/app/routers/deployments.py` — build
- `services/system_generator/app/routers/proposals.py` — confirm
- `services/identity/app/routers/admin_roles.py` — create/update/delete
(~75 lines across 7 files)

### Test Script

**NEW** `tests/test_phase4_audit_events.py` (~200 lines)

```python
"""Phase 4: Audit events are captured for all state-changing operations.

Setup: user_A performs CRUD operations, admin queries audit events.
Verifies: real events replace mock data; events are filterable.
"""
# --- PRE-CHECK: verify mock data is gone ---
# T4-01: GET /audit/events as admin → 200, returns real data (not 5 hardcoded)

# --- CREATE OPERATIONS PRODUCE EVENTS ---
# T4-02: user_a creates agent → check audit event exists (action="agent.create")
# T4-03: user_a creates workspace → audit event (action="workspace.create")
# T4-04: user_a creates mob → audit event (action="mob.create")
# T4-05: user_a creates guardrail → audit event (action="guardrail.create")

# --- UPDATE OPERATIONS ---
# T4-06: user_a updates agent → audit event (action="agent.update")
# T4-07: user_a bind_skills → audit event (action="agent.bind_skills")

# --- DELETE OPERATIONS ---
# T4-08: user_a deletes agent → audit event (action="agent.delete")

# --- AUDIT EVENT FIELDS ---
# T4-09: verify event has: actor_id, actor_email, actor_role, action, resource_type, resource_id, department, occurred_at
# T4-10: verify event details JSONB contains relevant context (e.g., agent name)

# --- QUERY FILTERS ---
# T4-11: GET /audit/events?action=agent.create → only agent.create events
# T4-12: GET /audit/events?resource_type=agent → only agent events
# T4-13: GET /audit/events?department=Engineering → scoped by department

# --- ACCESS CONTROL ---
# T4-14: non-admin GET /audit/events → 403
# T4-15: admin GET /audit/events → 200

# --- ADMIN ROLE CHANGES ---
# T4-16: admin creates role → audit event (action="role.create")
# T4-17: admin assigns role → audit event (action="user.role_assign")
```

Pattern: After each state-changing operation, immediately query `GET /audit/events?action={expected}` and verify the latest event matches. Total: 17 test cases.

### Frontend Changes

**MODIFY** `frontend/packages/user-portal/src/features/admin/AdminSecurityPage.tsx` (~30 lines)
- Replace mock/static audit event display with real API call to `GET /audit/events`
- Add filter controls: action type, resource type, department, date range
- Connect to real data from the backend (currently may show placeholder or mock data)

**MODIFY** `frontend/packages/admin-portal/src/features/security/SecurityPage.tsx`
- Same changes for the standalone admin portal

---

## Phase 5: Quota + Department Throttle Enforcement (C2, M3)

**PR**: `feat(rbac): enforce user quotas and department throttles on resource creation`
**~250 lines | Risk: Medium**

### Problem
QuotaService exists with check/consume/release + internal HTTP endpoints, but NO service calls them. Department throttles stored in governance.department_throttles but never checked.

### Changes

**NEW** `packages/a2tw_common/a2tw_common/quota.py` (~75 lines)
- `enforce_user_quota(identity_client, user_id, resource_type)` — calls identity service `/internal/quota/consume`, raises 429 if exceeded
- `enforce_department_throttle(session, department, resource_type)` — queries governance.department_throttles, counts current usage across department, raises 429 if exceeded

**MODIFY** `services/core_domain/app/config.py` — add `identity_service_url` (~3 lines)

**MODIFY** `services/core_domain/app/main.py` — init IdentityClient on app.state (~5 lines)

**MODIFY** creation routers to call quota enforcement before INSERT, release on DELETE:
- `services/core_domain/app/routers/agents.py` — consume "agents" quota + check dept throttle on create; release on delete (~25 lines)
- `services/core_domain/app/routers/workspaces.py` — consume "workspaces" quota + dept throttle on create; release on delete (~25 lines)
- `services/core_domain/app/routers/mobs.py` — dept throttle check on create (~15 lines)

**MODIFY** `services/core_domain/app/services/workspace_service.py`
- `assign_mob` — count existing MOBs per workspace, compare against user's `max_mobs_per_workspace` (~25 lines)

### Error Handling
Quota service failure → allow operation + log warning (never block users due to infra issues)

### Test Script

**NEW** `tests/test_phase5_quotas.py` (~250 lines)

```python
"""Phase 5: User quota + department throttle enforcement.

Setup:
  - Create user with role linked to quota_template (max_agents=3, max_workspaces=2)
  - Set department throttle for "QA" dept (max_agents=5)
  - Test both user-level and department-level limits

Requires: identity service internal endpoints accessible.
"""
# --- SETUP ---
# Create quota template: max_agents=3, max_workspaces=2, max_mobs_per_workspace=2
# Create role linked to this template
# Create test user with this role in department "QA-test"
# Set department throttle: max_agents=5 for "QA-test"

# --- USER QUOTA: AGENTS ---
# T5-01: create agent 1 → 200
# T5-02: create agent 2 → 200
# T5-03: create agent 3 → 200
# T5-04: create agent 4 → 429 (user quota exceeded: 3/3)
# T5-05: delete agent 3 → 200 (releases quota)
# T5-06: create agent 4 → 200 (quota freed: 3/3 again)

# --- USER QUOTA: WORKSPACES ---
# T5-07: create workspace 1 → 200
# T5-08: create workspace 2 → 200
# T5-09: create workspace 3 → 429 (user quota exceeded: 2/2)

# --- PER-WORKSPACE MOB QUOTA (M3) ---
# T5-10: assign mob 1 to workspace 1 → 200
# T5-11: assign mob 2 to workspace 1 → 200
# T5-12: assign mob 3 to workspace 1 → 429 (max_mobs_per_workspace=2)
# T5-13: assign mob 1 to workspace 2 → 200 (different workspace, fresh count)

# --- DEPARTMENT THROTTLE ---
# Create user_b in same department "QA-test" with max_agents=10 (generous user quota)
# T5-14: user_b creates agents until department total = 5 → 200 each
# T5-15: user_b creates agent 6 → 429 (department throttle: 5/5)

# --- ADMIN BYPASS ---
# T5-16: admin can see quota status but quotas don't apply to admin operations

# --- VERIFY 429 RESPONSE FORMAT ---
# T5-17: verify 429 response includes: resource_type, current_usage, limit
```

Total: 17 test cases.

### Frontend Changes

**MODIFY** `frontend/packages/user-portal/src/features/assistants/AssistantsPage.tsx` (~15 lines)
- On 429 from create agent, show quota-exceeded alert with current/limit from response body

**MODIFY** `frontend/packages/user-portal/src/features/workspaces/WorkspaceDetailPage.tsx` (~15 lines)
- On 429 from assign MOB, show "MOB limit reached for this workspace" alert
- Show current MOB count vs limit in the workspace summary section

**MODIFY** `frontend/packages/user-portal/src/features/dept/DeptUsersPage.tsx` (~10 lines)
- Show quota usage progress bars per member (already partially implemented — verify it reads from real data)

Note: The global 429 handler from Phase 1 catches all quota errors with a notification. These per-page changes add contextual messaging.

---

## Phase 6: Authorized Resource Enforcement (C3)

**PR**: `feat(rbac): enforce resource authorization on skill binding and model selection`
**~200 lines | Risk: High (can block skill binding if governance tables empty)**

### Changes

**NEW** `packages/a2tw_common/a2tw_common/resource_auth.py` (~60 lines)
- `check_resource_authorized(session, resource_type, resource_id, department)` → checks governance.authorized_resources + governance.department_resource_selections
- **Graceful fallback**: if NO rows exist in authorized_resources for that type, allow all (no restrictions configured). Only enforce when admin has populated the catalog.

**MODIFY** `services/core_domain/app/services/agent_service.py`
- `bind_skills` — check each skill_id against authorized resources before binding (~25 lines)
- `create_agent`, `update_agent` — check model_id against authorized resources (~20 lines)

**MODIFY** `services/core_domain/app/routers/agents.py` — pass `user["department"]` to service calls (~10 lines)

### Test Script

**NEW** `tests/test_phase6_resource_auth.py` (~200 lines)

```python
"""Phase 6: Two-tier resource authorization enforcement.

Setup:
  - Admin adds skills/models to authorized_resources
  - Admin pushes some to "Engineering" dept, not to "Finance" dept
  - User in Engineering can bind authorized skills; user in Finance cannot

Key: graceful fallback — empty catalog means no restrictions.
"""
# --- EMPTY CATALOG (graceful fallback) ---
# T6-01: bind any skill when authorized_resources is empty → 200 (no restrictions)
# T6-02: create agent with any model when catalog empty → 200

# --- POPULATE CATALOG ---
# Admin adds skill_A and model_X to authorized_resources
# Admin pushes skill_A and model_X to "Engineering" department
# Admin does NOT push to "Finance"

# --- AUTHORIZED SKILL BINDING ---
# T6-03: Engineering user bind skill_A → 200 (authorized + dept-selected)
# T6-04: Engineering user bind skill_B (not in catalog) → 403
# T6-05: Finance user bind skill_A (in catalog but not pushed to Finance) → 403
# T6-06: Admin bind any skill → 200 (admin bypass)

# --- AUTHORIZED MODEL SELECTION ---
# T6-07: Engineering user create agent with model_X → 200
# T6-08: Engineering user create agent with model_Y (not authorized) → 403
# T6-09: Finance user create agent with model_X → 403 (not pushed to Finance)

# --- REVOKING ---
# Admin removes skill_A from authorized_resources
# T6-10: Engineering user bind skill_A → 403 (revoked globally)

# --- PARTIAL CATALOG ---
# Admin adds skill_C to catalog but does NOT push to any department
# T6-11: Engineering user bind skill_C → 403 (not pushed to dept)
# T6-12: Admin pushes skill_C to Engineering
# T6-13: Engineering user bind skill_C → 200
```

Total: 13 test cases.

### Frontend Changes

**MODIFY** `frontend/packages/user-portal/src/features/assistants/AgentDetailPage.tsx` (~30 lines)
- Skills tab: filter skill marketplace to only show authorized skills for user's department
- Model selector: filter to only show authorized models
- On 403 from skill binding, show "This skill is not authorized for your department" instead of generic error

**MODIFY** `frontend/packages/user-portal/src/features/assistants/AgentCreatePage.tsx` (~15 lines)
- Model dropdown: fetch authorized models from a new endpoint or filter client-side based on catalog

---

## Phase 7: Mandatory Guardrail Enforcement (C4)

**PR**: `feat(rbac): enforce mandatory guardrails on deployment readiness`
**~200 lines | Risk: Medium**

### Changes

**NEW** `scripts/migrations/002_guardrail_bindings.sql`
```sql
CREATE TABLE guardrails.agent_guardrail_bindings (
    agent_id UUID NOT NULL, guardrail_id UUID NOT NULL,
    bound_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (agent_id, guardrail_id),
    FOREIGN KEY (guardrail_id) REFERENCES guardrails.guardrail_configs(id) ON DELETE CASCADE
);
```

**MODIFY** `scripts/init-schemas.sql` — add table (~20 lines)

**MODIFY** `services/guardrail/app/services/guardrail_service.py`
- Add `bind_to_agent`, `unbind_from_agent`, `get_agent_guardrails` methods (~40 lines)

**MODIFY** `services/guardrail/app/routers/guardrails.py`
- `PUT /guardrails/{id}/agents/{agent_id}`, `DELETE /guardrails/{id}/agents/{agent_id}`, `GET /agents/{agent_id}/guardrails` (~30 lines)

**MODIFY** `services/core_domain/app/services/workspace_readiness.py`
- Replace hardcoded `guardrails_set = True` with real check: query mandatory guardrails, verify all workspace agents have them bound (~40 lines)

**MODIFY** `services/deployment/app/services/build_orchestrator.py`
- `validate_and_scan` step: accept pre-computed readiness check, block if mandatory guardrails missing (~30 lines)

### Test Script

**NEW** `tests/test_phase7_mandatory_guardrails.py` (~200 lines)

```python
"""Phase 7: Mandatory guardrail enforcement on deployment.

Setup:
  - Admin creates mandatory guardrail (is_mandatory=true)
  - User creates workspace with agents
  - Verify: deployment blocked without guardrail binding; allowed after binding
"""
# --- GUARDRAIL BINDING ENDPOINTS ---
# T7-01: PUT /guardrails/{id}/agents/{agent_id} → 200 (bind)
# T7-02: GET /agents/{agent_id}/guardrails → 200 (list bindings)
# T7-03: DELETE /guardrails/{id}/agents/{agent_id} → 200 (unbind)

# --- WORKSPACE READINESS ---
# Admin creates mandatory guardrail "safety-filter"
# User creates workspace → agent → mob → assigns mob to workspace

# T7-04: GET /workspaces/{id}/readiness (no guardrail bound) → guardrails_set: false
# T7-05: bind mandatory guardrail to agent
# T7-06: GET /workspaces/{id}/readiness → guardrails_set: true

# --- DEPLOYMENT BLOCKING ---
# T7-07: POST /deployments/build (mandatory guardrail NOT bound) → 400/422 with error "mandatory guardrail missing"
# T7-08: bind mandatory guardrail to all agents in workspace
# T7-09: POST /deployments/build → 200 (or accepted)

# --- NO MANDATORY GUARDRAILS CONFIGURED ---
# T7-10: when no guardrails have is_mandatory=true, readiness check → guardrails_set: true
# T7-11: deployment proceeds without any guardrail bindings

# --- MULTIPLE MANDATORY GUARDRAILS ---
# Admin creates 2 mandatory guardrails
# T7-12: bind only guardrail 1 → readiness check fails (missing guardrail 2)
# T7-13: bind guardrail 2 → readiness check passes

# --- OWNERSHIP ON BINDING ---
# T7-14: user_b cannot bind guardrail to user_a's agent → 403
```

Total: 14 test cases.

### Frontend Changes

**MODIFY** `frontend/packages/user-portal/src/features/guardrails/GuardrailsPage.tsx` (~40 lines)
- Add "Bind to Agent" action on each guardrail card → calls `PUT /guardrails/{id}/agents/{agent_id}`
- Add agent selector modal for binding

**MODIFY** `frontend/packages/user-portal/src/features/assistants/AgentDetailPage.tsx` (~20 lines)
- Add "Guardrails" tab showing bound guardrails via `GET /agents/{agent_id}/guardrails`
- Show mandatory guardrails with a lock icon (cannot unbind)

**MODIFY** `frontend/packages/user-portal/src/features/workspaces/WorkspaceDetailPage.tsx` (~15 lines)
- Readiness check: update guardrails_set display to show which mandatory guardrails are missing per agent
- Show actionable links to bind missing guardrails

---

## Phase 8: Suspension Expiry + Permission Request API (H2, H5)

**PR**: `feat(rbac): add suspension expiry and permission request endpoints`
**~300 lines | Risk: Low-Medium**

### Changes

**NEW** `scripts/migrations/003_suspension_expiry.sql`
```sql
ALTER TABLE identity.users ADD COLUMN suspended_by UUID;
ALTER TABLE identity.users ADD COLUMN suspended_at TIMESTAMPTZ;
ALTER TABLE identity.users ADD COLUMN suspension_expires_at TIMESTAMPTZ;
CREATE INDEX idx_users_suspension_expires ON identity.users(suspension_expires_at) WHERE status = 'suspended';
```

**MODIFY** `services/identity/app/routers/admin_users.py`
- Add/update `PATCH /admin/users/{user_id}/status` to accept `duration_hours`. For dept_admin: max 48h. Sets suspension_expires_at. (~60 lines)

**NEW** `services/identity/app/services/suspension_reactivator.py` (~40 lines)
- `reactivate_expired_suspensions()` — UPDATE users SET status='active' WHERE suspended AND suspension_expires_at <= NOW()
- Runs as periodic asyncio task every 60 seconds during identity service lifespan

**NEW** `services/audit_governance/app/routers/permission_requests.py` (~80 lines)
- `GET /permission-requests` (admin), `GET /permission-requests/mine` (any user)
- `POST /permission-requests` (any user), `PATCH /permission-requests/{id}/decide` (admin)

**NEW** `services/audit_governance/app/schemas/permission_request.py` (~30 lines)

### Test Script

**NEW** `tests/test_phase8_suspension_and_permissions.py` (~250 lines)

```python
"""Phase 8: Suspension expiry + permission request workflow.

Part A: Suspension with time-limited expiry
Part B: Permission request CRUD + approval workflow
"""
# === PART A: SUSPENSION EXPIRY ===

# --- SETUP ---
# Create test_user via dev-login
# Get dept_admin and superadmin IDs

# --- DEPT ADMIN 48H LIMIT ---
# T8-01: dept_admin suspend user with duration_hours=24 → 200
# T8-02: verify user status = "suspended"
# T8-03: verify suspension_expires_at is ~24h from now
# T8-04: verify suspended_by = dept_admin user_id
# T8-05: dept_admin suspend user with duration_hours=72 → 400 (exceeds 48h limit)
# T8-06: superadmin suspend user with duration_hours=72 → 200 (no limit for superadmin)

# --- SUSPENDED USER BLOCKED ---
# T8-07: suspended user calls GET /agents → 403 ("User account is not active")

# --- MANUAL REACTIVATION ---
# T8-08: dept_admin reactivate user before expiry → 200
# T8-09: user calls GET /agents → 200 (works again)

# --- AUTO-REACTIVATION ---
# T8-10: suspend user with expires_at in the past (or 1 second from now)
# T8-11: wait ~2 seconds or trigger reactivator manually
# T8-12: verify user status is back to "active"

# --- SUPERADMIN NO-EXPIRY SUSPENSION ---
# T8-13: superadmin suspend without duration_hours → 200 (permanent, no expires_at)
# T8-14: verify suspension_expires_at is NULL
# T8-15: auto-reactivator does NOT reactivate this user

# === PART B: PERMISSION REQUESTS ===

# --- CREATE REQUEST ---
# T8-16: user POST /permission-requests → 201
#   body: {requested_policy: {...}, justification: "Need deployment access"}
# T8-17: verify response has id, status="pending"

# --- LIST REQUESTS ---
# T8-18: user GET /permission-requests/mine → includes the request
# T8-19: admin GET /permission-requests → includes the request
# T8-20: other_user GET /permission-requests/mine → does NOT include it

# --- DECIDE REQUEST ---
# T8-21: admin PATCH /permission-requests/{id}/decide → 200
#   body: {status: "approved", review_comment: "Granted"}
# T8-22: verify request status = "approved", reviewer_id = admin

# --- REJECT ---
# T8-23: create another request, admin rejects it
# T8-24: verify status = "rejected" with review_comment

# --- NON-ADMIN CANNOT DECIDE ---
# T8-25: regular user PATCH /permission-requests/{id}/decide → 403
```

Total: 25 test cases.

### Frontend Changes

**MODIFY** `frontend/packages/user-portal/src/features/admin/UsersPage.tsx` (~30 lines)
- Suspension action: add "Duration (hours)" input field in the suspend modal
- Show `suspension_expires_at` in user detail (countdown or datetime)
- Show `suspended_by` as the actor who suspended
- For dept_admin: cap duration input at 48h with validation message

**MODIFY** `frontend/packages/admin-portal/src/features/users/UsersPage.tsx`
- Same changes for standalone admin portal

**NEW** `frontend/packages/user-portal/src/features/permission-requests/PermissionRequestsPage.tsx` (~80 lines)
- User view: "My Requests" list with status badges (pending/approved/rejected)
- "New Request" form: requested_policy JSON editor + justification textarea
- Route: add `/permission-requests` to user routes in `routes.tsx`

**NEW** `frontend/packages/user-portal/src/features/admin/PermissionRequestsAdminPage.tsx` (~60 lines)
- Admin view: pending requests queue with approve/reject buttons
- Review comment input on decision
- Route: add `/admin/permission-requests` to admin routes

---

## Phase 9: Departments Entity Table (H1)

**PR**: `feat(rbac): create departments table with FK migration`
**~300 lines | Risk: HIGH (breaking schema change — requires data migration)**

### Changes

**NEW** `scripts/migrations/004_departments_table.sql`
1. CREATE TABLE `identity.departments` (id UUID, name VARCHAR UNIQUE, timestamps)
2. INSERT INTO departments from `SELECT DISTINCT department FROM identity.users`
3. ALTER TABLE identity.users ADD COLUMN `department_id UUID`
4. Backfill department_id from department name
5. ADD FK constraint (nullable initially)
6. Add department_id to governance.department_throttles and department_resource_selections
7. Do NOT drop old VARCHAR columns yet (phase 2 migration later)

**MODIFY** `scripts/init-schemas.sql` — add departments table (~20 lines)

**MODIFY** `packages/a2tw_common/a2tw_common/auth.py` — include department_id in auth query result (~10 lines)

**MODIFY** `services/identity/app/routers/admin_departments.py` — add proper CRUD endpoints for departments entity (~60 lines)

**MODIFY** `packages/a2tw_common/a2tw_common/dependencies.py` — update check_dept_scope to also use department_id (~10 lines)

### Test Script

**NEW** `tests/test_phase9_departments.py` (~200 lines)

```python
"""Phase 9: Departments as proper entity with FK.

Tests: department CRUD, FK integrity, migration correctness, scope enforcement.
"""
# --- MIGRATION VERIFICATION ---
# T9-01: SELECT * FROM identity.departments → contains rows for each distinct department
# T9-02: SELECT department_id FROM identity.users WHERE department = 'Engineering' → NOT NULL
# T9-03: all users with non-empty department have department_id populated

# --- DEPARTMENT CRUD ---
# T9-04: admin POST /admin/departments {name: "NewDept"} → 201
# T9-05: admin GET /admin/departments → includes "NewDept"
# T9-06: admin PATCH /admin/departments/{id} {name: "RenamedDept"} → 200
# T9-07: admin DELETE /admin/departments/{id} (no users) → 200
# T9-08: admin DELETE /admin/departments/{id} (has users) → 409 (FK constraint)

# --- DUPLICATE PREVENTION ---
# T9-09: admin POST /admin/departments {name: "Engineering"} → 409 (already exists)

# --- USER CREATION VALIDATES DEPARTMENT ---
# T9-10: dev-login with department="ValidDept" (exists) → 200
# T9-11: dev-login with department="NonExistentDept" → auto-creates or rejects (design choice)

# --- DEPARTMENT SCOPING STILL WORKS ---
# T9-12: dept_admin GET /dept/users → only users in their department
# T9-13: dept_admin access other department → 403
# T9-14: superadmin can override department param → 200

# --- GOVERNANCE TABLES MIGRATED ---
# T9-15: department_throttles have department_id populated
# T9-16: department_resource_selections have department_id populated

# --- BACKWARD COMPATIBILITY ---
# T9-17: old department string column still readable (not dropped yet)
# T9-18: auth response includes both department and department_id
```

Total: 18 test cases.

### Frontend Changes

**MODIFY** `frontend/packages/user-portal/src/features/admin/DepartmentsPage.tsx` (~40 lines)
- Replace string-based department display with proper entity CRUD
- Add "Create Department" button + modal (name input)
- Add "Rename" and "Delete" actions to department rows
- Department delete shows warning if users are assigned

**MODIFY** `frontend/packages/admin-portal/src/features/departments/DepartmentsPage.tsx`
- Same CRUD UI for standalone admin portal

---

## Phase 10: Compliance Calculator + Two-Tier Skill Approval (H3, M2)

**PR**: `feat(rbac): add compliance score calculator and two-tier skill approval`
**~300 lines | Risk: Low (new features, no existing behavior changed)**
**Depends on**: Phase 7 (guardrail bindings table), Phase 9 (department FK)

### Changes

**NEW** `services/audit_governance/app/services/compliance_calculator.py` (~100 lines)
- Computes 5 weighted dimensions: harness_completeness (0.25), guardrail_enablement (0.25), credential_compliance (0.20), incident_score (0.15), remediation_timeliness (0.15)

**NEW** `services/audit_governance/app/routers/compliance.py` (~50 lines)
- `POST /compliance/compute/{user_id}` (admin), `GET /compliance/scores/{user_id}`, `GET /compliance/scores` (admin)

**NEW** `scripts/migrations/005_skill_approval_scope.sql`
```sql
ALTER TABLE skills.skill_approvals ADD COLUMN approval_scope VARCHAR(20) NOT NULL DEFAULT 'platform';
ALTER TABLE skills.skill_approvals ADD COLUMN approved_for_department VARCHAR(200);
```

**MODIFY** `services/core_domain/app/routers/skills.py`
- Approval endpoint: dept_admin → scope='department'; global admin → scope='platform'
- Skill binding: check approval_scope to restrict department-scoped skills (~40 lines)

### Test Script

**NEW** `tests/test_phase10_compliance_and_approval.py` (~250 lines)

```python
"""Phase 10: Compliance score computation + two-tier skill approval.

Part A: Compliance calculator
Part B: Two-tier skill approval (department vs platform scope)
"""
# === PART A: COMPLIANCE SCORES ===

# --- SETUP ---
# user_a has: 2 agents (1 with harness, 1 without), 1 guardrail binding, valid credential

# --- COMPUTE SCORE ---
# T10-01: admin POST /compliance/compute/{user_a_id} → 200
# T10-02: verify response has overall_score, harness_completeness, guardrail_enablement,
#          credential_compliance, incident_score, remediation_timeliness
# T10-03: verify harness_completeness = 0.5 (1 of 2 agents has harness)
# T10-04: verify label assigned (excellent/good/needs_improvement/high_risk)

# --- QUERY SCORES ---
# T10-05: GET /compliance/scores/{user_a_id} → latest score
# T10-06: admin GET /compliance/scores → all users' scores
# T10-07: non-admin GET /compliance/scores → 403

# --- SCORE IMPROVES AFTER ADDING HARNESS ---
# T10-08: add harness to second agent
# T10-09: recompute → harness_completeness = 1.0
# T10-10: overall_score increased

# === PART B: TWO-TIER SKILL APPROVAL ===

# --- SETUP ---
# user_a (Engineering) creates skill, submits for approval

# --- DEPT ADMIN APPROVES (department scope) ---
# T10-11: dept_admin POST /skills/{id}/approve → 200
# T10-12: verify approval_scope = "department"
# T10-13: verify approved_for_department = "Engineering"

# --- DEPARTMENT-SCOPED VISIBILITY ---
# T10-14: Engineering user can bind this skill → 200
# T10-15: Finance user cannot bind this skill → 403 (dept-scoped)
# T10-16: admin can bind any skill → 200

# --- GLOBAL ADMIN APPROVES (platform scope) ---
# T10-17: global admin POST /skills/{id}/approve → 200
# T10-18: verify approval_scope = "platform"
# T10-19: Finance user can now bind this skill → 200 (platform-wide)

# --- SCOPE OVERRIDE ---
# T10-20: dept_admin cannot set approval_scope="platform" → 403
# T10-21: global admin can set approval_scope="department" (restrict to specific dept)
```

Total: 21 test cases.

### Frontend Changes

**NEW** `frontend/packages/user-portal/src/features/admin/CompliancePage.tsx` (~80 lines)
- Compliance score dashboard: table of users with scores, labels (color-coded badges)
- Drill-down: click user → see 5 dimension breakdown (radar chart or bar chart)
- "Compute Score" button per user (calls `POST /compliance/compute/{user_id}`)
- Route: add `/admin/compliance` to admin routes + sidebar

**MODIFY** `frontend/packages/user-portal/src/features/admin/SkillsPage.tsx` (~20 lines)
- Approval action: add scope selector (department / platform)
- Department-scope auto-fills current department for dept_admin
- Global admin sees both options
- Display `approval_scope` badge on approved skills ("Dept: Engineering" vs "Platform")

**MODIFY** `frontend/packages/user-portal/src/features/dept/DeptSkillsPage.tsx` (~15 lines)
- Dept admin approval always sets scope="department" (no selector needed, just informational badge)
- Show "Approved for: {department}" on department-approved skills

---

## Future Phases (M5)

Frontend permission hooks (formerly M4) are now integrated into Phase 3 (`usePermission` hook + action button hiding).

**Remaining feature gaps (M5)**: Department harness templates, markdown resource view (react-markdown already used in StudioPage + WorkspaceDetailPage — extend to all resource detail pages), SIEM integration (EventBridge → CloudWatch), quota alert notifications, escalation request workflow. Each an independent PR, no blockers.

---

## Dependency Graph

```
Phase 1 ──┐
Phase 2 ──┤── Phase 6 (needs ownership checks)
Phase 3 ──┘
Phase 4 (independent)
Phase 5 (independent)
Phase 7 ──┐── Phase 10 (needs guardrail bindings + department FK)
Phase 8 ──┘
Phase 9 ──┘
```

**Recommended order**: 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9 → 10

---

## Migration SQL Files

| File | Phase | Purpose |
|------|-------|---------|
| `scripts/migrations/001_audit_events.sql` | 4 | governance.audit_events table |
| `scripts/migrations/002_guardrail_bindings.sql` | 7 | guardrails.agent_guardrail_bindings |
| `scripts/migrations/003_suspension_expiry.sql` | 8 | Suspension expiry columns |
| `scripts/migrations/004_departments_table.sql` | 9 | identity.departments + FK migration |
| `scripts/migrations/005_skill_approval_scope.sql` | 10 | Skill approval scope column |

---

## New Files (30)

### Backend Code Files (15)

| File | Phase |
|------|-------|
| `packages/a2tw_common/a2tw_common/ownership.py` | 1 |
| `packages/a2tw_common/a2tw_common/permissions.py` | 3 |
| `packages/a2tw_common/a2tw_common/audit.py` | 4 |
| `packages/a2tw_common/a2tw_common/quota.py` | 5 |
| `packages/a2tw_common/a2tw_common/resource_auth.py` | 6 |
| `scripts/migrations/001_audit_events.sql` | 4 |
| `scripts/migrations/002_guardrail_bindings.sql` | 7 |
| `scripts/migrations/003_suspension_expiry.sql` | 8 |
| `scripts/migrations/004_departments_table.sql` | 9 |
| `scripts/migrations/005_skill_approval_scope.sql` | 10 |
| `services/identity/app/services/suspension_reactivator.py` | 8 |
| `services/audit_governance/app/routers/permission_requests.py` | 8 |
| `services/audit_governance/app/routers/compliance.py` | 10 |
| `services/audit_governance/app/services/compliance_calculator.py` | 10 |
| `services/audit_governance/app/schemas/permission_request.py` | 8 |

### Frontend Code Files (5)

| File | Phase |
|------|-------|
| `frontend/packages/user-portal/src/hooks/usePermission.ts` | 3 |
| `frontend/packages/user-portal/src/features/permission-requests/PermissionRequestsPage.tsx` | 8 |
| `frontend/packages/user-portal/src/features/admin/PermissionRequestsAdminPage.tsx` | 8 |
| `frontend/packages/user-portal/src/features/admin/CompliancePage.tsx` | 10 |
| (admin-portal equivalents where applicable) | 8, 10 |

### Test Scripts (10)

| File | Phase | Cases |
|------|-------|-------|
| `tests/test_phase1_ownership_core_domain.py` | 1 | 16 |
| `tests/test_phase2_ownership_other_services.py` | 2 | 16 |
| `tests/test_phase3_permissions.py` | 3 | 20 |
| `tests/test_phase4_audit_events.py` | 4 | 17 |
| `tests/test_phase5_quotas.py` | 5 | 17 |
| `tests/test_phase6_resource_auth.py` | 6 | 13 |
| `tests/test_phase7_mandatory_guardrails.py` | 7 | 14 |
| `tests/test_phase8_suspension_and_permissions.py` | 8 | 25 |
| `tests/test_phase9_departments.py` | 9 | 18 |
| `tests/test_phase10_compliance_and_approval.py` | 10 | 21 |

---

## Test Scripts Summary

| File | Phase | Test Cases |
|------|-------|------------|
| `tests/test_phase1_ownership_core_domain.py` | 1 | 16 |
| `tests/test_phase2_ownership_other_services.py` | 2 | 16 |
| `tests/test_phase3_permissions.py` | 3 | 20 |
| `tests/test_phase4_audit_events.py` | 4 | 17 |
| `tests/test_phase5_quotas.py` | 5 | 17 |
| `tests/test_phase6_resource_auth.py` | 6 | 13 |
| `tests/test_phase7_mandatory_guardrails.py` | 7 | 14 |
| `tests/test_phase8_suspension_and_permissions.py` | 8 | 25 |
| `tests/test_phase9_departments.py` | 9 | 18 |
| `tests/test_phase10_compliance_and_approval.py` | 10 | 21 |
| **Total** | | **177** |

All test scripts follow the existing pattern from `tests/test_backend_services.py`:
- Raw `urllib.request` HTTP calls (no pytest fixtures)
- `X-Dev-User-Id` header for authentication
- Dynamic user creation via `/api/v1/auth/dev-login`
- Context dict for sharing state between tests
- Console output with PASS/FAIL per test case
- Exit code 0 (all pass) or 1 (any fail) for CI integration

## Verification Plan

After each phase:
1. Run the existing test suite: `python tests/test_backend_services.py` — all 90 tests pass (regression)
2. Run the phase-specific test script: `python tests/test_phase{N}_*.py` — all new tests pass
3. Apply migration SQL if applicable: `psql -f scripts/migrations/00{N}_*.sql`

**Run order per phase**:
```bash
# 1. Apply migration (if any for this phase)
PGPASSWORD=devpassword psql -h localhost -U dev -d agent2theworld -f scripts/migrations/00X_*.sql

# 2. Restart affected services (pick up code changes)
make run-identity &
make run-core-domain &
# ... etc

# 3. Run regression suite
python tests/test_backend_services.py

# 4. Run phase-specific tests
python tests/test_phase{N}_*.py
```

---

## Success Criteria

- [ ] No GET endpoint leaks resources the caller doesn't own (C1)
- [ ] Department throttles enforced on resource creation (C2)
- [ ] Skill binding + model selection check authorized_resources (C3)
- [ ] Mandatory guardrails block deployment when not bound (C4)
- [ ] All state-changing operations produce real audit events (C5)
- [ ] Dept_admin permissions checked from JSONB, not auto-allowed (H4)
- [ ] Readonly role cannot write (M1)
- [ ] Departments are a proper entity with FK (H1)
- [ ] Suspension expiry auto-reactivates; dept_admin max 48h (H2)
- [ ] Compliance scores computed, not hardcoded (H3)
- [ ] Permission request API functional (H5)
- [ ] Two-tier skill approval: department vs platform scope (M2)
- [ ] Per-workspace MOB quota enforced (M3)
- [ ] All existing tests pass after every phase
