# RBAC

## Concept

RBAC in A2TW is the single authority that answers "is this caller allowed to
do this thing?" for every microservice on the platform. It is owned by the
`identity` service (port 8001) and exposed to peers over two surfaces: a
shared Python package (`a2tw_common`) that runs in-process inside each
service's FastAPI app, and an HTTP endpoint (`POST /api/v1/internal/authorize`)
for callers that don't speak Python. The model has four role levels because
the platform has a three-tier operational hierarchy — superadmin runs the
platform, dept_admin runs a single department's tenancy, and user/readonly
are the two consumer tiers (write-capable vs view-only). Levels are encoded
as small integers (lower = more privileged) so `role_level <= threshold`
comparisons are the canonical guard; permissions are JSONB `resource:action`
strings stored on the role row.

| Level | Name | Guard dependency | Scope |
|-------|------|------------------|-------|
| 0 | `superadmin` | `require_global_admin` | Platform-wide, bypasses all checks |
| 1 | `dept_admin` | `require_dept_admin` / `require_admin` | Own department only |
| 2 | `user` | `get_current_user` + `has_permission` | Their own resources |
| 3 | `readonly` | `get_current_user` | Read-only |

## Data model

Core tables live in the `identity` schema; the resource-authorization
catalog lives in `governance`. See `../03-data-model.md` for the full table
inventory and migration history.

| Schema | Table | Purpose | Key columns |
|--------|-------|---------|-------------|
| `identity` | `users` | Identity principals | `id`, `email`, `department`, `department_id`, `role_id`, `status`, `suspension_expires_at` |
| `identity` | `roles` | Role definitions | `id`, `name`, `level` (0-3), `permissions` JSONB, `quota_template_id`, `is_system` |
| `identity` | `quota_templates` | Default quota per role | `max_workspaces`, `max_agents`, `monthly_token_limit`, ... |
| `identity` | `user_quota_overrides` | Per-user quota bumps | `user_id` PK, override columns |
| `identity` | `departments` | First-class department | `id`, `name` |
| `governance` | `authorized_resources` | Global catalog published by superadmin | `resource_type`, `resource_id`, `status`, `source_metadata` JSONB |
| `governance` | `department_resource_selections` | Dept enables catalog entry | `(department, resource_type, resource_id)` unique |
| `governance` | `department_throttles` | Dept-level quota cap | `department`, `max_agents`, ... |
| `governance` | `department_knowledge_bases` | Dept KBs | `department`, `status` (`draft`/`published`/`archived`) |

`roles.permissions` is a JSONB array of strings: `"resource:action"`,
`"resource:*"`, or `"*:*"`. Superadmin rows are granted `["*:*"]` by seed
data but also get bypassed at the code layer via `role_level == 0`.

## Key files

Server-side (`services/identity/`):

- `app/main.py` — mounts all nine RBAC routers under `/api/v1`
  (`services/identity/app/main.py:78`).
- `app/services/authorization_service.py:33` — `AuthorizationService.authorize()`
  is the single authoritative permission check; Redis cache-aside over a
  Postgres join against `identity.users` + `identity.roles`.
- `app/services/auth_service.py:20` — `AuthService.dev_login()` creates or
  finds a user and writes a session into Redis at `a2tw:sess:data:{sid}`.
- `app/services/role_service.py` — CRUD for `identity.roles` (permissions
  array written via `CAST(:permissions AS jsonb)` at
  `services/identity/app/services/role_service.py:77`).
- `app/services/user_service.py:109` — `assign_role()`; only called from
  `require_global_admin`-guarded route (D-021).
- `app/services/quota_service.py` — sibling to authz; shares the Redis
  cache-aside shape.
- `app/services/suspension_reactivator.py:14` — background task that
  clears `status='suspended'` rows whose `suspension_expires_at` has
  passed, every 30 s.
- `app/routers/auth.py`, `profile.py`, `admin_users.py`, `admin_roles.py`,
  `admin_quotas.py`, `admin_departments.py`, `dept_admin.py`,
  `user_resources.py`, `internal.py` — HTTP surface (see next section).

Shared helpers (`packages/a2tw_common/a2tw_common/`) — imported by every
service:

- `auth.py:40` — `resolve_user_from_headers()`: resolves dev-auth via
  `X-Dev-User-Id` / `X-Dev-User-Email` (or query-param fallback for
  EventSource clients); used by every service's `get_current_user`.
- `dependencies.py:89-118` — `require_admin` (level <=1), `require_global_admin`
  (level 0), `require_dept_admin` (level <=1 with dept scope),
  `check_dept_scope(user, target_department)`.
- `permissions.py:12` — `has_permission(user, resource, action)` and
  `require_write_permission()` — the in-process check that mirrors
  `AuthorizationService` without a Redis/DB round-trip (uses the
  permissions array already on the user dict).
- `ownership.py:14` — `verify_ownership()`: row-level owner check with
  admin bypass at `role_level <= 1`.
- `dept_scope.py:35` — `assert_owner_dept_scope()`: run a caller-supplied
  `SELECT ... department FROM ...` join and 403 unless the admin is
  scoped to that dept. Treats NULL department as unassigned and always
  fails scope.
- `resource_auth.py:22` — `check_resource_authorized()`: the two-tier
  catalog gate (`authorized_resources` + `department_resource_selections`)
  with admin bypass and graceful bootstrap fallback.

## API surface

All routes are mounted under `/api/v1`.

### Reader (any authenticated user)

| Method | Path | Guard |
|--------|------|-------|
| GET | `/profile` | `get_current_user` |
| GET | `/profile/resources/catalog` | `get_current_user` |
| GET | `/profile/resources/catalog/{catalog_id}` | `get_current_user` |
| GET | `/profile/resources/knowledge-bases` | `get_current_user` |

### Writer (admins)

| Method | Path | Guard |
|--------|------|-------|
| PATCH | `/profile` | `get_current_user` (self only) |
| GET | `/admin/users` | `require_admin` — dept admin scope-coerced at `admin_users.py:33` |
| GET | `/admin/users/{id}` | `require_admin` + `check_dept_scope` |
| PATCH | `/admin/users/{id}/role` | `require_global_admin` (D-021) |
| PATCH | `/admin/users/{id}/status` | `require_admin`; dept admin capped at 48h suspension (`admin_users.py:98-102`) |
| GET/POST/PATCH/DELETE | `/admin/roles[/{id}]` | `require_global_admin` (cannot delete `is_system=true` rows — `role_service.py:98`) |
| GET/POST/PATCH | `/admin/quotas[/{id}]` | `require_global_admin` |
| GET/PUT/DELETE | `/admin/departments[/{d}/throttles]` | `require_global_admin` |
| GET/POST/DELETE | `/admin/catalog[/{id}]` | `require_global_admin` |
| POST | `/admin/catalog/import` | `require_global_admin` — bulk |
| POST | `/admin/resources` | `require_global_admin` — push catalog entry to a dept |
| POST | `/admin/resources/batch` | `require_global_admin` — fan-out |
| POST | `/admin/resources/push-category` | `require_global_admin` |
| GET | `/admin/inventory` | `require_global_admin` — browse `skills.skills` for import |
| GET | `/dept/dashboard` | `require_dept_admin` |
| GET | `/dept/users` | `require_dept_admin` |
| PUT | `/dept/users/{id}/quotas` | `require_dept_admin` (quota override, not role) |
| GET | `/dept/catalog[/{id}]` | `require_dept_admin` — read-only global catalog |
| GET/POST/DELETE | `/dept/resources[/{id}]` | `require_dept_admin` — enable/disable for own dept |
| GET/POST/PATCH/DELETE | `/dept/knowledge-bases[/{id}]` | `require_dept_admin` |

### Internal (service-to-service, no dev-auth)

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/internal/authorize` | `AuthorizationService.authorize()` — returns `{allowed, reason}` |
| POST | `/internal/quota/check` | Quota availability |
| POST | `/internal/quota/consume` | Reserve quota units |
| POST | `/internal/quota/release` | Release quota units |

Additionally, `POST /api/v1/auth/dev-login` and `POST /api/v1/auth/logout`
do not require authentication — they are the entry points.

## Request flow

A permission check for "user X calls `POST /proposals`" goes through two
layers: (1) the shared `get_current_user` dependency resolves identity
from request headers in every service, and (2) the caller's route either
invokes `has_permission()` in-process (fast path, no network) or calls
`POST /internal/authorize` against the identity service (slow path, used
by non-Python peers). The slow path is what `AuthorizationService.authorize()`
in `authorization_service.py:33` implements:

```
caller                FastAPI route            a2tw_common            identity svc           Redis            Aurora
  │                        │                        │                      │                    │                 │
  │── POST /proposals ────▶│                        │                      │                    │                 │
  │   X-Dev-User-Id: u1    │                        │                      │                    │                 │
  │                        │─ Depends(get_current_user)                    │                    │                 │
  │                        │                        │─ resolve_user_from_headers (auth.py:40)   │                 │
  │                        │                        │  SELECT u.*, r.permissions FROM users JOIN roles …         │
  │                        │                        │                      │                    │                 ├─▶ row
  │                        │                        │◀─────────────────────┤                    │                 │
  │                        │  user dict w/ permissions[] + role_level                           │                 │
  │                        │                                                                    │                 │
  │                        │─ has_permission(user, "generator", "create")  (permissions.py:12) │                 │
  │                        │    if role_level == 0: return True      ◀── superadmin shortcut   │                 │
  │                        │    else: scan permissions[] for exact / resource:* / *:*          │                 │
  │                        │                                                                    │                 │
  │                        │     (non-Python callers only)                                      │                 │
  │                        │─ POST /internal/authorize ───────────────────────────────────────▶│                 │
  │                        │                                              AuthorizationService │                 │
  │                        │                                              ├─ GET perm_version ─▶│                 │
  │                        │                                              ├─ GET perm:check:… ─▶│ (HIT: return)  │
  │                        │                                              │                     │ (MISS)         │
  │                        │                                              ├─ SELECT users JOIN roles ────────────▶│
  │                        │                                              │                     │                 ├─▶ row
  │                        │                                              ├─ if role_level==0: cache True, return │
  │                        │                                              ├─ else eval perms[], cache, return     │
  │                        │◀──── {allowed, reason} ──────────────────────┤                     │                 │
  │                        │                                                                    │                 │
  │◀── 201 / 403 ──────────┤                                                                    │                 │
```

Cache key shape: `a2tw:perm:check:{user_id}:v{version}:{resource}:{action}`
with 60 s TTL (`authorization_service.py:91`). Invalidation is version-bump
via `INCR a2tw:perm_version:{user_id}` (`authorization_service.py:97`) —
cheap and atomic; no key scanning.

## Extending this feature

### Add a new permission (e.g. `generator:replay`)

1. Pick the `resource:action` string. Convention: `resource` matches the
   service/domain noun already in use (`generator`, `agents`, `skills`).
2. Add it to the relevant seed role rows. For system roles (`is_system=true`),
   this is a migration: `UPDATE identity.roles SET permissions = permissions
   || '["generator:replay"]'::jsonb WHERE name IN ('user', 'dept_admin')`.
3. Guard the route. In-process call: `require_write_permission(user,
   "generator", "replay")` at the top of the handler (see
   `services/system_generator/app/routers/proposals.py:136`).
4. Bump cache for anyone who already has a Redis entry: call
   `AuthorizationService.invalidate_permissions(user_id)` from the
   migration runner, or just let the 60 s TTL expire.

### Add a role level

Rare and touches the seed plus every guard that does integer
comparisons. Order of operations:

1. Insert the new row into `identity.roles` with the new `level` and a
   sensible `permissions` array. Pick a level that slots into the
   existing ordering without shifting existing numbers (e.g. 4 for
   `viewer-plus` below `readonly`).
2. If the new role should be an admin tier, update
   `packages/a2tw_common/a2tw_common/dependencies.py:89-107` —
   `require_admin` / `require_dept_admin` currently check `> 1`. Same for
   `ownership.py:43` (`role_level <= 1` admin bypass) and
   `resource_auth.py:36` (`role_level <= 1` skip).
3. If it's below user, no dependency code change is needed — the
   permissions array alone gates capabilities.
4. Add a seeded quota template row if the role should own resources.

### Add a dept-scoped resource type (e.g. `vector_store`)

1. Superadmin publishes a catalog entry via `POST /admin/catalog` —
   inserts into `governance.authorized_resources` with
   `resource_type='vector_store'`.
2. Dept admin enables it for their department via `POST /dept/resources`
   (writes `governance.department_resource_selections`).
3. The service that serves the resource calls
   `check_resource_authorized(session, "vector_store", resource_id,
   user.department, user.role_level)` from `resource_auth.py:22` at the
   top of its handler. Admins skip. If no `authorized_resources` rows
   exist for `vector_store`, all IDs are allowed (bootstrapping).
4. If the resource has a per-row owner, pair the above with
   `verify_ownership()` or `assert_owner_dept_scope()` depending on whether
   the owner column lives in the resource table or needs a join.

## Gotchas

- **D-021: dept admins can't change roles or quota templates.** They
  can override *per-user quotas* within their dept (`PUT
  /dept/users/{id}/quotas`, `dept_admin.py:258`) but not role assignment
  (that endpoint is `require_global_admin` at `admin_users.py:68`). Do
  not relax this without an ADR.
- **Graceful-bootstrap fallback.** `check_resource_authorized()` returns
  without raising when `SELECT COUNT(*) FROM governance.authorized_resources
  WHERE resource_type = :rtype` is 0 (`resource_auth.py:49-53`). This is
  intentional for onboarding a new resource type, but it means forgetting
  to seed a single catalog row leaves that type wide open. Audit the
  catalog before claiming a resource type is "RBAC-gated".
- **Suspended entries still count as catalog-present.** The count in
  `resource_auth.py:42-49` counts ALL rows, not only `status='active'`.
  A type with only suspended entries still triggers restrictions — the
  suspended resource ID is not in any selection, so it 403s on step 2.
- **Fail-closed semantics.** `AuthorizationService.authorize()` returns
  `allowed=False` with `reason="user_not_found"` or `"user_inactive"`
  (`authorization_service.py:59-63`) before ever reaching the permission
  scan. Non-active users get zero access regardless of cache state.
- **Redis write failure is swallowed, not the read.** `_cache_result`
  logs and returns on exception (`authorization_service.py:89-93`), so a
  Redis outage quietly falls back to Aurora on every request. A Redis
  *read* error currently raises — the surrounding handler returns 500. If
  you care about partial-Redis outages, wrap the `GET` at line 42.
- **`suspension_reactivator` holds its own session.** It runs every 30 s
  from `main.py:39` via a background task. If it crashes during an
  update, the session is rolled back on the next loop iteration; a user
  with a past `suspension_expires_at` stays suspended until the loop
  recovers.
- **Dev-auth is header-based, not cookie-based.** Every call must set
  `X-Dev-User-Id` or `X-Dev-User-Email`; the only query-param fallback is
  for EventSource clients (`auth.py:53-57`). Don't expose query-param auth
  to new endpoints — it leaks user IDs into access logs.
- **Dept admin's "override dept" is a global-admin-only escape hatch.**
  `dept_admin.py:23-31` lets level 0 pass `?department=...` to any `/dept/*`
  endpoint. Level 1 ignores the override and uses `user["department"]`.
  Don't add a level-1 override — it bypasses D-021's intent.
- **Permission invalidation is per-user, not per-role.** Editing a role's
  permissions array via `PATCH /admin/roles/{id}` does NOT bump the cache
  for users holding that role. You need to `INCR a2tw:perm_version:{uid}`
  per user, or wait 60 s. `role_service.update_role()` is silent on this.
