# Component Model: Identity & Access Service

## 1. Overview

Centralized identity, authentication, authorization, and RBAC service. Acts as the single source of truth for user profiles, roles, permissions, and quotas.

## 2. Mapped User Stories

- **EP-01**: US-0101 (parse department/title), US-0102 (view profile), US-0103 (edit profile)
- **EP-11**: US-1101 (RBAC roles), US-1102 (quotas), US-1103 (role assignment), US-1104 (permission audit)

## 3. Responsibilities

1. **User Lifecycle**: registration (via SSO), profile CRUD, avatar upload.
2. **SSO Integration**: handle SAML/OIDC callbacks from IAM Identity Center, extract department/title claims.
3. **RBAC Engine**: define roles, permission sets, role-user mapping, role hierarchy inheritance.
4. **Quota Management**: define and enforce resource quotas per role/user.
5. **Permission Checking**: expose a fast `POST /authorize` endpoint for other services to validate permissions.
6. **Audit Reports**: generate permission allocation and usage reports.

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| ORM | SQLAlchemy 2.0 (async) |
| Database | Aurora PostgreSQL (Serverless v2) |
| Cache | ElastiCache Redis — permission lookups, session data |
| Object Storage | S3 — avatar images |
| Auth Provider | Amazon Cognito User Pool + IAM Identity Center |

## 5. API Surface

### Public APIs (via API Gateway)

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/profile | Get current user profile | US-0102 |
| PATCH | /api/v1/profile | Update display name, avatar | US-0103 |
| POST | /api/v1/profile/avatar | Upload avatar image | US-0103 |
| GET | /api/v1/admin/users | List all users (admin) | US-1103 |
| PATCH | /api/v1/admin/users/:id/role | Assign role to user | US-1103 |
| POST | /api/v1/admin/users/batch-role | Batch role assignment | US-1103 |
| GET | /api/v1/admin/roles | List roles | US-1101 |
| POST | /api/v1/admin/roles | Create custom role | US-1101 |
| PUT | /api/v1/admin/roles/:id | Update role permissions | US-1101 |
| GET | /api/v1/admin/quotas | List quota templates | US-1102 |
| PUT | /api/v1/admin/quotas/:userId | Override user quota | US-1102 |
| GET | /api/v1/admin/audit/permissions | Permission audit report | US-1104 |

### Internal APIs (service-to-service, gRPC)

| Method | Description | Callers |
|--------|-------------|---------|
| `Authorize(userId, resource, action)` | Check if user can perform action on resource | All services |
| `GetQuota(userId, resourceType)` | Get remaining quota for resource type | Agent, MOB, Workspace services |
| `ConsumeQuota(userId, resourceType, amount)` | Decrement quota (idempotent) | Agent, MOB, Workspace services |

## 6. Data Model (key entities)

```
User {
  id: UUID (PK)
  cognito_sub: String (unique)
  email: String (unique)
  display_name: String
  avatar_url: String?
  department: String
  job_title: String
  role_id: UUID (FK → Role)
  status: Enum(active, suspended, deactivated)
  created_at, updated_at: Timestamp
}

Role {
  id: UUID (PK)
  name: String (unique)
  level: Int (hierarchy: 0=superadmin, 1=dept_admin, 2=user, 3=readonly)
  permissions: JSONB  // Set of permission strings
  quota_template_id: UUID (FK → QuotaTemplate)
  is_system: Boolean  // System-defined roles cannot be deleted
}

QuotaTemplate {
  id: UUID (PK)
  name: String
  max_workspaces: Int
  max_mobs_per_workspace: Int
  max_agents: Int
  max_deployed_systems: Int
  monthly_token_limit: BigInt
  storage_limit_bytes: BigInt
}

QuotaUsage {
  user_id: UUID (FK → User)
  resource_type: Enum
  current_usage: BigInt
  period_start: Date
}
```

## 7. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `UserCreated` | New user SSO login | Notification, Audit |
| `RoleChanged` | Admin changes user role | Audit, Notification |
| `QuotaExceeded` | User hits 80%/90%/100% quota | Notification |
| `PermissionAuditGenerated` | Scheduled/manual audit | Admin & Governance |

## 8. Scaling & Performance

- **Permission checks** are the hottest path — cached in Redis with 60s TTL, invalidated on role change.
- Read replicas for Aurora PostgreSQL for audit/reporting queries.
- Expected load: ~500 permission checks/sec at steady state.

## 9. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 0.5 vCPU / 1GB |
| Min / Max tasks | 2 / 8 |
| Health check | `GET /health` |

## 10. Resilience: Circuit Breaker

All services call `Authorize(userId, resource, action)` via gRPC to validate permissions. This makes the Identity & Access Service the hottest shared dependency in the platform. A circuit breaker pattern protects against cascading failures when this service is degraded or unavailable.

### Circuit Breaker States

```
┌──────────┐   5 consecutive failures    ┌──────────┐
│  CLOSED  │ ──────── within 10s ───────→ │   OPEN   │
│ (normal) │                              │(fallback)│
└──────────┘                              └────┬─────┘
     ↑                                         │
     │     probe succeeds                      │ every 10s: allow
     └──────────────────── HALF-OPEN ←─────────┘ 1 probe request
                           │
                           │ probe fails → back to OPEN
```

| State | Behavior |
|-------|----------|
| **Closed** | All requests pass through to Identity Service normally. Failure counter tracks consecutive failures. |
| **Open** | Circuit opens after 5 consecutive failures within a 10-second window. All authorization requests are served from the **Redis stale cache** (last-known permissions with extended TTL of 5 minutes during outage). No requests reach Identity Service. |
| **Half-Open** | Every 10 seconds, one probe request is allowed through to Identity Service. If the probe succeeds, circuit closes and normal operation resumes. If the probe fails, circuit returns to open state. |

### Fallback: Redis Stale Cache

- Every successful `Authorize()` response is written to Redis with a standard 60-second TTL.
- When the circuit is open, the cache switches to **stale-read mode**: the TTL is extended to 5 minutes, and callers read last-known permissions even if the entry has passed its normal TTL.
- Stale cache entries are tagged with `stale: true` so that audit logs can record that a permission decision was based on cached (potentially outdated) data.
- If no cache entry exists for a given user/resource/action, the fallback is **deny** (fail-closed).

### Caller Implementation Requirements

All services that call `Authorize()` must implement the following resilience pattern:

| Setting | Value |
|---------|-------|
| Timeout | 2 seconds per request |
| Retry | 1 retry with 500ms backoff (before circuit breaker trips) |
| Fallback | Read from Redis stale cache when circuit is open |
| Library | `tenacity` (Python) for retry/backoff, custom circuit breaker with Redis-backed state or `pybreaker` |

### Monitoring

- Circuit breaker state changes (closed -> open, open -> half-open, half-open -> closed) emit events to EventBridge.
- A CloudWatch custom metric `identity_circuit_breaker_state` tracks the current state (0=closed, 1=half-open, 2=open).
- An alarm triggers when the circuit opens, notifying the on-call team via SNS.
- Dashboard widget shows circuit breaker state history alongside Identity Service error rate and latency P99.
