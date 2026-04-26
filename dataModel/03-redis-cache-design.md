# Redis Cache Design

## 1. Key Namespace Design

All Redis keys follow a strict prefix convention to prevent collisions, enable monitoring, and support key-based eviction policies.

### 1.1 Prefix Convention

```
a2tw:{domain}:{entity}:{identifier}[:{qualifier}]
```

| Segment | Description | Examples |
|---------|-------------|---------|
| `a2tw` | Application prefix (Agent2TheWorld) -- prevents collision if Redis is shared | Always `a2tw` |
| `domain` | Service or functional domain | `perm`, `quota`, `guard`, `rate`, `sess`, `dash`, `budget`, `audit`, `cb`, `res`, `cost`, `copilot` |
| `entity` | The type of cached entity | `check`, `usage`, `config`, `window`, `data`, `snap`, `counter`, `level`, `state`, `discover`, `rollup`, `ctx` |
| `identifier` | Primary identifier (usually a UUID or composite ID) | `user-001`, `agent-001`, `user-001:agents:read` |
| `qualifier` | Optional further scoping (period, sub-key, etc.) | `2026-04`, `success_rate` |

### 1.2 Domain Registry

| Domain Prefix | Owning Service | Description |
|:-------------|:-------------|:-----------|
| `a2tw:perm` | Identity & Access | Permission check cache |
| `a2tw:quota` | Identity & Access | Quota usage cache |
| `a2tw:guard` | Guardrail | Guardrail configuration cache |
| `a2tw:rate` | API Gateway / BFF | Rate limiting sliding windows |
| `a2tw:sess` | BFF / Identity | User session data |
| `a2tw:dash` | Monitoring / BFF | Dashboard snapshot cache |
| `a2tw:budget` | Cost Intelligence | Token budget counters |
| `a2tw:cost` | Cost Intelligence | Cost rollup cache for dashboards |
| `a2tw:audit` | Audit Platform | Audit level resolution cache |
| `a2tw:cb` | Cross-cutting | Circuit breaker state |
| `a2tw:res` | Credential & Resource | Discovered resource cache |
| `a2tw:copilot` | Platform Copilot | Copilot context cache |
| `a2tw:inv` | Cross-cutting | Cache invalidation channels |

---

## 2. Complete Key Catalog

### 2.1 Permission Cache

| Key Pattern | Data Type | TTL | Example Key | Example Value | Invalidation Trigger | Size Estimate |
|------------|:---------:|:---:|-------------|---------------|---------------------|:-------------:|
| `a2tw:perm:check:{userId}:{resource}:{action}` | STRING | 60s | `a2tw:perm:check:user-001:agents:create` | `"1"` (allowed) or `"0"` (denied) | `RoleChanged`, `UserRoleAssigned` events | 1 byte |
| `a2tw:perm:roles:{userId}` | HASH | 60s | `a2tw:perm:roles:user-001` | `{ "role_id": "role-001", "role_name": "user", "level": "2", "permissions_hash": "abc123" }` | `RoleChanged`, `UserRoleAssigned` events | ~200 bytes |
| `a2tw:perm:policy:{roleId}` | STRING (JSON) | 300s | `a2tw:perm:policy:role-001` | JSON blob of permissions array | `RoleChanged` event | ~2 KB |

### 2.2 Quota Cache

| Key Pattern | Data Type | TTL | Example Key | Example Value | Invalidation Trigger | Size Estimate |
|------------|:---------:|:---:|-------------|---------------|---------------------|:-------------:|
| `a2tw:quota:usage:{userId}:{quotaType}` | STRING | 300s | `a2tw:quota:usage:user-001:agents` | `"7"` (current count) | Agent create/delete events | 5 bytes |
| `a2tw:quota:limit:{userId}:{quotaType}` | STRING | 300s | `a2tw:quota:limit:user-001:agents` | `"25"` (max allowed) | `QuotaTemplateChanged` event | 5 bytes |

### 2.3 Guardrail Cache

| Key Pattern | Data Type | TTL | Example Key | Example Value | Invalidation Trigger | Size Estimate |
|------------|:---------:|:---:|-------------|---------------|---------------------|:-------------:|
| `a2tw:guard:config:{agentId}` | STRING (JSON) | 60s | `a2tw:guard:config:agent-001` | JSON: effective guardrail rules (merged mandatory + agent-specific) | `GuardrailConfigChanged` event | ~3 KB |
| `a2tw:guard:template:{templateId}` | STRING (JSON) | 300s | `a2tw:guard:template:tpl-001` | JSON: guardrail template definition | `GuardrailTemplateChanged` event | ~2 KB |

### 2.4 Rate Limiting

| Key Pattern | Data Type | TTL | Example Key | Example Value | Invalidation Trigger | Size Estimate |
|------------|:---------:|:---:|-------------|---------------|---------------------|:-------------:|
| `a2tw:rate:window:{userId}:{endpoint}` | SORTED SET | Auto-pruned (window size + buffer) | `a2tw:rate:window:user-001:api_v1_agents` | Members: `{requestId}`, scores: `{timestamp_ms}` | Self-cleaning via ZREMRANGEBYSCORE | ~50 bytes per request in window |
| `a2tw:rate:global:{endpoint}` | SORTED SET | Auto-pruned | `a2tw:rate:global:api_v1_generator` | Members: `{requestId}`, scores: `{timestamp_ms}` | Self-cleaning | ~50 bytes per request |

### 2.5 Session Data

| Key Pattern | Data Type | TTL | Example Key | Example Value | Invalidation Trigger | Size Estimate |
|------------|:---------:|:---:|-------------|---------------|---------------------|:-------------:|
| `a2tw:sess:data:{sessionId}` | HASH | 24h | `a2tw:sess:data:sess-abc123` | `{ "user_id": "user-001", "email": "jane@corp.com", "role": "user", "department": "Data Eng", "cognito_sub": "sub-xyz", "login_at": "2026-04-11T09:00:00Z", "ip": "10.0.10.5", "mfa_verified": "true" }` | User logout, session expiry, forced invalidation | ~500 bytes |
| `a2tw:sess:user:{userId}` | SET | 24h | `a2tw:sess:user:user-001` | `{ "sess-abc123", "sess-def456" }` (active session IDs) | Session create/destroy | ~100 bytes |

### 2.6 Dashboard Snapshots

| Key Pattern | Data Type | TTL | Example Key | Example Value | Invalidation Trigger | Size Estimate |
|------------|:---------:|:---:|-------------|---------------|---------------------|:-------------:|
| `a2tw:dash:snap:{userId}` | STRING (JSON) | 15s | `a2tw:dash:snap:user-001` | JSON: pre-rendered dashboard data (agent counts, active deployments, recent notifications summary) | TTL-based (short-lived) | ~2 KB |
| `a2tw:dash:system:{deploymentId}:{metric}` | STRING | 30s | `a2tw:dash:system:deploy-001:success_rate` | `"98.5"` | TTL-based | 10 bytes |
| `a2tw:dash:admin:overview` | STRING (JSON) | 30s | `a2tw:dash:admin:overview` | JSON: admin dashboard summary (total users, deployments, cost MTD) | TTL-based | ~1 KB |

### 2.7 Token Budget Counters

| Key Pattern | Data Type | TTL | Example Key | Example Value | Invalidation Trigger | Size Estimate |
|------------|:---------:|:---:|-------------|---------------|---------------------|:-------------:|
| `a2tw:budget:counter:{scope}:{scopeId}:{period}:tokens` | STRING (integer) | End of period + 48h | `a2tw:budget:counter:user:user-001:2026-04:tokens` | `"1800000"` (token count) | Reset at period boundary | 10 bytes |
| `a2tw:budget:counter:{scope}:{scopeId}:{period}:cost_cents` | STRING (integer) | End of period + 48h | `a2tw:budget:counter:user:user-001:2026-04:cost_cents` | `"12745"` | Reset at period boundary | 10 bytes |
| `a2tw:budget:limit:{scope}:{scopeId}` | HASH | 1h | `a2tw:budget:limit:user:user-001` | `{ "budget_cents": "200000", "enforcement": "notify_only", "thresholds": "[50,80,90,100,120]" }` | `BudgetUpdated` event | ~200 bytes |

### 2.8 Cost Dashboard Cache

| Key Pattern | Data Type | TTL | Example Key | Example Value | Invalidation Trigger | Size Estimate |
|------------|:---------:|:---:|-------------|---------------|---------------------|:-------------:|
| `a2tw:cost:rollup:{scope}:{scopeId}:{period}` | STRING (JSON) | 5m | `a2tw:cost:rollup:user:user-001:2026-04` | JSON: current month cost summary with breakdown | TTL-based, refreshed on dashboard load | ~2 KB |
| `a2tw:cost:trend:{scope}:{scopeId}` | STRING (JSON) | 15m | `a2tw:cost:trend:user:user-001` | JSON: 30-day daily cost array for trend chart | TTL-based | ~3 KB |
| `a2tw:cost:admin:top-consumers` | STRING (JSON) | 60s | `a2tw:cost:admin:top-consumers` | JSON: top 10 consumers by cost | TTL-based | ~1 KB |

### 2.9 Audit Level Cache

| Key Pattern | Data Type | TTL | Example Key | Example Value | Invalidation Trigger | Size Estimate |
|------------|:---------:|:---:|-------------|---------------|---------------------|:-------------:|
| `a2tw:audit:level:{userId}` | STRING | 300s | `a2tw:audit:level:user-001` | `"standard"` (resolved effective audit level) | `AuditConfigChanged` event | 10 bytes |
| `a2tw:audit:level:dept:{deptName}` | STRING | 300s | `a2tw:audit:level:dept:Finance` | `"full"` | `AuditConfigChanged` event | 10 bytes |
| `a2tw:audit:level:global` | STRING | 300s | `a2tw:audit:level:global` | `"standard"` | `AuditConfigChanged` event | 10 bytes |

### 2.10 Circuit Breaker State

| Key Pattern | Data Type | TTL | Example Key | Example Value | Invalidation Trigger | Size Estimate |
|------------|:---------:|:---:|-------------|---------------|---------------------|:-------------:|
| `a2tw:cb:state:{serviceName}:{endpoint}` | HASH | None (managed by CB logic) | `a2tw:cb:state:identity-service:check-permission` | `{ "state": "closed", "failure_count": "2", "last_failure_at": "2026-04-11T09:30:00Z", "opened_at": "", "half_open_attempts": "0" }` | State transition logic | ~200 bytes |
| `a2tw:cb:halfopen:{serviceName}:{endpoint}` | STRING | 30s (half-open probe TTL) | `a2tw:cb:halfopen:identity-service:check-permission` | `"1"` (probe allowed flag) | Expires naturally; reset on state change | 1 byte |

### 2.11 Resource Discovery Cache

| Key Pattern | Data Type | TTL | Example Key | Example Value | Invalidation Trigger | Size Estimate |
|------------|:---------:|:---:|-------------|---------------|---------------------|:-------------:|
| `a2tw:res:discover:{userId}:{credentialId}` | STRING (JSON) | 300s | `a2tw:res:discover:user-001:cred-001` | JSON: discovered AWS resources (EC2, S3, Lambda counts + summaries) | Resource scan completion event | ~5 KB |

### 2.12 Copilot Context Cache

| Key Pattern | Data Type | TTL | Example Key | Example Value | Invalidation Trigger | Size Estimate |
|------------|:---------:|:---:|-------------|---------------|---------------------|:-------------:|
| `a2tw:copilot:ctx:{userId}` | STRING (JSON) | 30m | `a2tw:copilot:ctx:user-001` | JSON: hydrated context for Copilot (workspace summary, agent list, recent activity) | `affected_userId` invalidation, TTL | ~5 KB |

---

## 3. Cache-Aside Pattern

The standard read/write flow used by most cached entities (permission checks, guardrail configs, quota limits, resource discovery).

### 3.1 Read Flow

```
Client Request
    │
    ▼
┌─────────────┐    cache hit     ┌──────────┐
│  Service    │ ───────────────> │  Return   │
│  Handler    │                  │  Result   │
│             │                  └──────────┘
│  1. Build   │
│     cache   │    cache miss
│     key     │ ─────────────┐
│             │              │
│  2. Redis   │              ▼
│     GET     │    ┌─────────────────┐
│             │    │  Primary Store  │
│  3. Check   │    │  (PostgreSQL /  │
│     result  │    │   DynamoDB)     │
│             │    └────────┬────────┘
│  4. If miss:│             │
│     query   │◄────────────┘
│     primary │    result
│             │
│  5. Redis   │
│     SETEX   │
│     (with   │
│      TTL)   │
│             │
│  6. Return  │
└─────────────┘
```

### 3.2 Pseudocode

```python
async def get_with_cache(
    cache_key: str,
    ttl_seconds: int,
    fetch_fn: Callable[[], Awaitable[T]],
    serialize: Callable[[T], str] = json.dumps,
    deserialize: Callable[[str], T] = json.loads,
) -> T:
    """Generic cache-aside helper used across all services."""

    # Step 1: Try cache
    cached = await redis.get(cache_key)
    if cached is not None:
        metrics.increment("cache.hit", tags={"key_prefix": extract_prefix(cache_key)})
        return deserialize(cached)

    # Step 2: Cache miss -- fetch from primary store
    metrics.increment("cache.miss", tags={"key_prefix": extract_prefix(cache_key)})
    result = await fetch_fn()

    # Step 3: Populate cache (fire-and-forget to avoid blocking response)
    if result is not None:
        await redis.setex(cache_key, ttl_seconds, serialize(result))

    return result


# Usage example: permission check
async def check_permission(user_id: str, resource: str, action: str) -> bool:
    cache_key = f"a2tw:perm:check:{user_id}:{resource}:{action}"

    return await get_with_cache(
        cache_key=cache_key,
        ttl_seconds=60,
        fetch_fn=lambda: identity_repo.check_permission(user_id, resource, action),
        serialize=lambda allowed: "1" if allowed else "0",
        deserialize=lambda val: val == "1",
    )
```

### 3.3 Write Flow (Cache Invalidation on Write)

When the underlying data changes, the cache entry is **deleted** (not updated). The next read triggers a cache miss and repopulates from the primary store.

```python
async def update_agent(agent_id: str, update: AgentUpdate) -> Agent:
    # Step 1: Write to primary store
    agent = await agent_repo.update(agent_id, update)

    # Step 2: Invalidate related cache entries
    await redis.delete(f"a2tw:guard:config:{agent_id}")  # guardrail config may change

    # Step 3: Publish event (triggers downstream cache invalidation)
    await eventbridge.put_event("AgentUpdated", {"agent_id": agent_id})

    return agent
```

---

## 4. Write-Through Patterns

For certain high-frequency read paths where a cache miss is too expensive (even briefly), we use write-through caching: the cache is updated **at the same time** as the primary store.

### 4.1 Permission Cache (Write-Through on Role Change)

When a role's permissions change, all permission cache entries for users with that role must be updated immediately -- not just invalidated and lazily repopulated.

```python
# Triggered by EventBridge: RolePermissionsChanged
async def handle_role_permissions_changed(event: dict):
    role_id = event["detail"]["role_id"]
    new_permissions = event["detail"]["permissions"]

    # Step 1: Update the role policy cache
    await redis.setex(
        f"a2tw:perm:policy:{role_id}",
        300,
        json.dumps(new_permissions),
    )

    # Step 2: Find all users with this role
    users = await identity_repo.get_users_by_role(role_id)

    # Step 3: Delete all permission check entries for these users
    # (Pipeline for efficiency)
    async with redis.pipeline(transaction=False) as pipe:
        for user in users:
            # Delete all cached permission checks for this user
            # Using SCAN to find matching keys (prefix match)
            async for key in redis.scan_iter(f"a2tw:perm:check:{user.id}:*"):
                pipe.delete(key)
            # Update the role hash
            pipe.hset(f"a2tw:perm:roles:{user.id}", mapping={
                "role_id": role_id,
                "role_name": user.role_name,
                "level": str(user.role_level),
                "permissions_hash": hashlib.sha256(json.dumps(new_permissions).encode()).hexdigest()[:12],
            })
            pipe.expire(f"a2tw:perm:roles:{user.id}", 60)
        await pipe.execute()
```

**Why write-through here**: Permission checks happen on every API request. A 60-second TTL means a role change could take up to 60 seconds to take effect. For security-sensitive operations (role demotion, permission revocation), we need immediate effect. Write-through ensures the cache reflects the new permissions within seconds of the change.

### 4.2 Guardrail Cache (Write-Through on Config Change)

```python
# Triggered by EventBridge: GuardrailConfigChanged
async def handle_guardrail_config_changed(event: dict):
    agent_id = event["detail"]["agent_id"]

    # Recompute effective guardrail config (merge mandatory + agent-specific)
    effective_config = await guardrail_service.compute_effective_config(agent_id)

    # Write directly to cache
    await redis.setex(
        f"a2tw:guard:config:{agent_id}",
        60,
        json.dumps(effective_config),
    )
```

**Why write-through here**: Guardrail configs are checked during agent runtime. If a security-critical guardrail is added, it must take effect immediately, not after the next cache miss.

### 4.3 Audit Level Cache (Write-Through on Config Change)

```python
# Triggered by EventBridge: AuditConfigChanged
async def handle_audit_config_changed(event: dict):
    scope_type = event["detail"]["scope_type"]
    scope_id = event["detail"]["scope_id"]
    new_level = event["detail"]["audit_level"]

    if scope_type == "global":
        await redis.setex("a2tw:audit:level:global", 300, new_level)
        # Invalidate all user-level caches (they inherit from global)
        async for key in redis.scan_iter("a2tw:audit:level:user-*"):
            await redis.delete(key)
    elif scope_type == "department":
        await redis.setex(f"a2tw:audit:level:dept:{scope_id}", 300, new_level)
        # Invalidate user caches in this department
        users = await identity_repo.get_users_by_department(scope_id)
        async with redis.pipeline(transaction=False) as pipe:
            for user in users:
                pipe.delete(f"a2tw:audit:level:{user.id}")
            await pipe.execute()
    elif scope_type == "user":
        await redis.setex(f"a2tw:audit:level:{scope_id}", 300, new_level)
```

---

## 5. Invalidation Strategy

### 5.1 Event-Driven Invalidation Architecture

```
Domain Service (e.g., Identity)
    │
    │ publishes event
    ▼
┌──────────────────┐
│   EventBridge    │
│                  │
│ Rule: match on   │
│ event type       │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐           ┌──────────────┐
│  Lambda:         │ ────────> │   Redis      │
│  CacheInvalidator│           │              │
│                  │           │  DEL keys    │
│  1. Parse event  │           │  PUBLISH     │
│  2. Determine    │           │  channel     │
│     affected keys│           │              │
│  3. DEL keys     │           └──────────────┘
│  4. PUBLISH      │
│     channel for  │
│     subscribers  │
└──────────────────┘
```

### 5.2 Per-Service Invalidation Rules

| Event Type | Source Service | Redis Keys Invalidated | Invalidation Method |
|-----------|:-------------|:----------------------|:-------------------|
| `RolePermissionsChanged` | Identity | `a2tw:perm:check:{userId}:*` for all users with role, `a2tw:perm:policy:{roleId}`, `a2tw:perm:roles:{userId}` | Write-through (section 4.1) |
| `UserRoleAssigned` | Identity | `a2tw:perm:check:{userId}:*`, `a2tw:perm:roles:{userId}` | DEL + PUBLISH |
| `QuotaTemplateChanged` | Identity | `a2tw:quota:limit:{userId}:*` for affected users | DEL |
| `AgentCreated/Updated/Deleted` | Agent Management | `a2tw:quota:usage:{userId}:agents`, `a2tw:guard:config:{agentId}` | DEL |
| `GuardrailConfigChanged` | Guardrail | `a2tw:guard:config:{agentId}` | Write-through (section 4.2) |
| `GuardrailTemplateChanged` | Guardrail | `a2tw:guard:template:{templateId}`, affected `a2tw:guard:config:*` | DEL cascade |
| `DeploymentStatusChanged` | Deployment | `a2tw:dash:snap:{userId}`, `a2tw:dash:system:{deploymentId}:*` | DEL |
| `BudgetUpdated` | Cost Intelligence | `a2tw:budget:limit:{scope}:{scopeId}` | DEL |
| `AuditConfigChanged` | Audit Platform | `a2tw:audit:level:*` (targeted) | Write-through (section 4.3) |
| `CredentialValidated` | Credential | `a2tw:res:discover:{userId}:{credentialId}` | DEL |
| `UserLoggedOut` | Identity | `a2tw:sess:data:{sessionId}`, `a2tw:sess:user:{userId}` | DEL |

### 5.3 PUBLISH/SUBSCRIBE for Multi-Instance Invalidation

When a service runs multiple ECS task replicas, each instance may hold in-process (L1) caches. Redis PUBLISH notifies all instances to clear their local caches:

```python
# Publisher (Lambda cache invalidator)
await redis.publish("a2tw:inv:permissions", json.dumps({
    "event": "RolePermissionsChanged",
    "role_id": "role-001",
    "affected_users": ["user-001", "user-002"],
}))

# Subscriber (each service instance, on startup)
async def start_cache_invalidation_listener():
    pubsub = redis.pubsub()
    await pubsub.subscribe("a2tw:inv:permissions", "a2tw:inv:guardrails", "a2tw:inv:quotas")

    async for message in pubsub.listen():
        if message["type"] == "message":
            channel = message["channel"]
            data = json.loads(message["data"])

            if channel == "a2tw:inv:permissions":
                # Clear any in-process permission caches
                local_perm_cache.clear_for_users(data["affected_users"])
            elif channel == "a2tw:inv:guardrails":
                local_guardrail_cache.clear_for_agent(data["agent_id"])
```

### 5.4 Fallback: TTL as Safety Net

Even with event-driven invalidation, every cache key has a TTL. This ensures:
- If an invalidation event is lost (EventBridge delivery failure, Lambda error), the stale data expires naturally.
- No key persists indefinitely in the "wrong" state.
- Maximum staleness is bounded by the TTL.

| Data Category | TTL | Maximum Staleness if Invalidation Fails |
|:-------------|:---:|:---------------------------------------|
| Permission checks | 60s | 60 seconds of stale permissions (acceptable for non-security-critical operations; security-critical changes use write-through) |
| Guardrail configs | 60s | 60 seconds (write-through covers immediate changes) |
| Quota usage | 300s | 5 minutes |
| Dashboard snapshots | 15-30s | Already expected to be slightly stale |
| Session data | 24h | Session invalidation is event-driven; TTL is the outer bound |
| Audit level | 300s | 5 minutes |
| Budget limits | 1h | 1 hour |

---

## 6. Rate Limiting Implementation

### 6.1 Sliding Window Algorithm

Rate limiting uses a **sorted set per user per endpoint**, where each member is a unique request ID scored by its timestamp in milliseconds.

```
SORTED SET: a2tw:rate:window:{userId}:{endpoint}
  ┌─────────────────────────────────────────────────┐
  │ Score (timestamp_ms)  │  Member (request_id)     │
  │───────────────────────┼──────────────────────────│
  │ 1712833200000         │ req-abc-001              │
  │ 1712833200150         │ req-abc-002              │
  │ 1712833200400         │ req-abc-003              │
  │ 1712833200800         │ req-abc-004              │
  │ 1712833201100         │ req-abc-005              │
  └───────────────────────┴──────────────────────────┘
```

### 6.2 Lua Script (Atomic Rate Check)

The entire rate-limit check is executed as an atomic Lua script to prevent race conditions:

```lua
-- rate_limit.lua
-- KEYS[1] = rate limit key (e.g., a2tw:rate:window:user-001:api_v1_agents)
-- ARGV[1] = current timestamp (milliseconds)
-- ARGV[2] = window size (milliseconds, e.g., 60000 for 1 minute)
-- ARGV[3] = max requests in window
-- ARGV[4] = unique request ID
-- ARGV[5] = key TTL (seconds, window_size_ms/1000 + buffer)

local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local request_id = ARGV[4]
local ttl = tonumber(ARGV[5])

-- Step 1: Remove entries outside the window
local window_start = now - window
redis.call('ZREMRANGEBYSCORE', key, '-inf', window_start)

-- Step 2: Count current entries in window
local count = redis.call('ZCARD', key)

-- Step 3: Check limit
if count >= limit then
    -- Rate limited: return remaining time until oldest entry expires
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local retry_after_ms = 0
    if #oldest > 0 then
        retry_after_ms = tonumber(oldest[2]) + window - now
    end
    return {0, count, retry_after_ms}  -- {allowed=0, current_count, retry_after_ms}
end

-- Step 4: Add this request
redis.call('ZADD', key, now, request_id)

-- Step 5: Set TTL on the key (auto-cleanup)
redis.call('EXPIRE', key, ttl)

-- Return: {allowed=1, current_count, remaining_capacity}
return {1, count + 1, limit - count - 1}
```

### 6.3 Python Integration

```python
import time
import uuid

# Load the Lua script once at startup
RATE_LIMIT_SCRIPT = redis.register_script(open("rate_limit.lua").read())

async def check_rate_limit(
    user_id: str,
    endpoint: str,
    window_ms: int = 60_000,
    max_requests: int = 100,
) -> tuple[bool, int, int]:
    """
    Returns: (allowed: bool, current_count: int, retry_after_ms: int)
    """
    key = f"a2tw:rate:window:{user_id}:{endpoint}"
    now_ms = int(time.time() * 1000)
    request_id = str(uuid.uuid4())
    ttl_seconds = (window_ms // 1000) + 10  # window + 10s buffer

    result = await RATE_LIMIT_SCRIPT(
        keys=[key],
        args=[now_ms, window_ms, max_requests, request_id, ttl_seconds],
    )

    allowed = bool(result[0])
    current_count = result[1]
    retry_after_ms = result[2]

    return allowed, current_count, retry_after_ms
```

### 6.4 Rate Limit Tiers

| Role | Window | Max Requests | Applies To |
|:-----|:------:|:------------:|:-----------|
| Free / trial user | 60s | 30 | All API endpoints |
| Standard user | 60s | 100 | All API endpoints |
| Power user | 60s | 300 | All API endpoints |
| Admin | 60s | 500 | All API endpoints |
| System Generator | 60s | 10 | `/api/v1/generator/sessions` (expensive LLM calls) |
| Global (per-endpoint) | 60s | 5,000 | Per endpoint across all users |

---

## 7. Token Budget Counters

### 7.1 Counter Design

Token budget counters track real-time consumption against configured limits. They are the Redis-side complement to DynamoDB cost-counters (which are the durable store).

```
Redis (real-time, sub-ms reads):
  a2tw:budget:counter:user:user-001:2026-04:tokens = "1800000"
  a2tw:budget:counter:user:user-001:2026-04:cost_cents = "12745"
  a2tw:budget:counter:ws:ws-001:2026-04:tokens = "3200000"
  a2tw:budget:counter:dept:data-eng:2026-04:cost_cents = "523000"

DynamoDB (durable, atomic increments):
  cost-counters table (same values, updated in parallel)
```

### 7.2 Increment Flow

```python
async def record_token_usage(
    user_id: str,
    workspace_id: str,
    department: str,
    tokens_in: int,
    tokens_out: int,
    cost_cents: int,
):
    total_tokens = tokens_in + tokens_out
    period = datetime.utcnow().strftime("%Y-%m")

    # Step 1: Atomic increments in Redis (all counters in a pipeline)
    async with redis.pipeline(transaction=True) as pipe:
        # User counters
        pipe.incrby(f"a2tw:budget:counter:user:{user_id}:{period}:tokens", total_tokens)
        pipe.incrby(f"a2tw:budget:counter:user:{user_id}:{period}:cost_cents", cost_cents)
        # Workspace counters
        pipe.incrby(f"a2tw:budget:counter:ws:{workspace_id}:{period}:tokens", total_tokens)
        # Department counters
        pipe.incrby(f"a2tw:budget:counter:dept:{department}:{period}:cost_cents", cost_cents)

        results = await pipe.execute()

    # Step 2: Check thresholds against the new user total
    new_user_cost_cents = results[1]  # second command's result

    # Fetch budget limit from cache
    budget = await get_with_cache(
        f"a2tw:budget:limit:user:{user_id}",
        ttl_seconds=3600,
        fetch_fn=lambda: budget_repo.get_budget_for_scope("user", user_id),
    )

    if budget:
        utilization_pct = (new_user_cost_cents / budget["budget_cents"]) * 100
        for threshold in budget["thresholds"]:
            if utilization_pct >= threshold and threshold > budget.get("last_triggered", 0):
                await eventbridge.put_event("BudgetThresholdReached", {
                    "user_id": user_id,
                    "threshold_pct": threshold,
                    "current_cents": new_user_cost_cents,
                    "budget_cents": budget["budget_cents"],
                })
                break

    # Step 3: Async write to DynamoDB (durable store) -- fire-and-forget to SQS
    await sqs.send_message(queue_url=COST_COUNTER_QUEUE, body=json.dumps({
        "user_id": user_id,
        "workspace_id": workspace_id,
        "department": department,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_cents": cost_cents,
        "period": period,
    }))
```

### 7.3 Counter Durability

Redis counters are **ephemeral** -- they may be lost on Redis restart. To maintain accuracy:

1. **DynamoDB is the source of truth**: The metering Lambda writes atomically to DynamoDB cost-counters.
2. **Redis is a fast read cache**: Counters in Redis are incremented in parallel for real-time dashboard rendering.
3. **Reconciliation**: Every hour, the aggregation Lambda reads DynamoDB counters and overwrites Redis counters to correct any drift.

```python
# Hourly reconciliation Lambda
async def reconcile_budget_counters():
    # For each active budget scope:
    for budget in await budget_repo.list_active_budgets():
        scope_key = f"{budget['scope_type']}:{budget['scope_id']}"
        period = budget["current_period"]

        # Read authoritative value from DynamoDB
        dynamo_counter = await cost_counter_repo.get_counter(
            scope_period=f"{budget['scope_type']}#{budget['scope_id']}#{period}",
            dimension="total",
        )

        if dynamo_counter:
            # Overwrite Redis with DynamoDB value
            await redis.set(
                f"a2tw:budget:counter:{scope_key}:{period}:cost_cents",
                str(dynamo_counter["cost_cents"]),
            )
            await redis.set(
                f"a2tw:budget:counter:{scope_key}:{period}:tokens",
                str(dynamo_counter["tokens_in"] + dynamo_counter["tokens_out"]),
            )
```

### 7.4 Period Rollover

At the start of each month, budget counters reset:

```python
# Triggered by EventBridge Scheduler at 00:00 UTC on the 1st of each month
async def rollover_budget_counters():
    new_period = datetime.utcnow().strftime("%Y-%m")

    for budget in await budget_repo.list_active_budgets():
        # Update DynamoDB budget record
        await budget_repo.update_period(budget["budget_id"], new_period)

        # Redis counters for the new period start at 0 (INCRBY on non-existent key = 0 + increment)
        # Old period keys expire naturally via TTL (end of period + 48h)
```

---

## 8. Circuit Breaker State

### 8.1 Why Redis-Backed

The Identity Service is called on every request for permission checks. If it becomes unavailable, all services need to know to stop calling it and fall back to cached permissions. A circuit breaker must be **shared across all service instances** -- hence Redis, not in-process state.

### 8.2 Key Design

```
a2tw:cb:state:{serviceName}:{endpoint}
    HASH with fields:
    - state: "closed" | "open" | "half_open"
    - failure_count: integer (consecutive failures)
    - last_failure_at: ISO timestamp
    - opened_at: ISO timestamp (when circuit opened)
    - half_open_attempts: integer
    - success_count: integer (consecutive successes in half-open)

a2tw:cb:halfopen:{serviceName}:{endpoint}
    STRING "1"
    TTL: 30 seconds
    Purpose: Only one probe request at a time in half-open state
```

### 8.3 State Transitions

```
        ┌──────────────────────────────────────────────┐
        │                                              │
        ▼                                              │
   ┌─────────┐   failure_count >= threshold   ┌────────────┐
   │ CLOSED  │ ──────────────────────────────> │   OPEN     │
   │         │                                 │            │
   │ Normal  │                                 │ All calls  │
   │ operation│                                │ rejected   │
   │         │ <────────────────────┐          │            │
   └─────────┘   success_count     │          └─────┬──────┘
                 >= recovery       │                │
                 threshold         │                │ after cooldown
                                   │                │ (TTL expires)
                            ┌──────┴───────┐        │
                            │  HALF_OPEN   │ <──────┘
                            │              │
                            │ Limited probe│
                            │ requests     │
                            │              │
                            └──────────────┘
                                   │
                                   │ probe fails
                                   │
                                   ▼
                              Back to OPEN
```

### 8.4 Implementation

```python
class RedisCircuitBreaker:
    def __init__(
        self,
        redis_client,
        service_name: str,
        endpoint: str,
        failure_threshold: int = 5,
        recovery_threshold: int = 3,
        cooldown_seconds: int = 30,
    ):
        self.redis = redis_client
        self.state_key = f"a2tw:cb:state:{service_name}:{endpoint}"
        self.halfopen_key = f"a2tw:cb:halfopen:{service_name}:{endpoint}"
        self.failure_threshold = failure_threshold
        self.recovery_threshold = recovery_threshold
        self.cooldown_seconds = cooldown_seconds

    async def can_execute(self) -> bool:
        state = await self.redis.hget(self.state_key, "state")

        if state is None or state == "closed":
            return True

        if state == "open":
            # Check if cooldown has expired (half-open probe allowed)
            probe = await self.redis.set(
                self.halfopen_key, "1",
                ex=self.cooldown_seconds,
                nx=True,  # only set if not exists (one probe at a time)
            )
            if probe:
                await self.redis.hset(self.state_key, "state", "half_open")
                await self.redis.hset(self.state_key, "half_open_attempts", "0")
                await self.redis.hset(self.state_key, "success_count", "0")
                return True
            return False  # Circuit open, another probe already in flight

        if state == "half_open":
            # Allow limited requests in half-open
            attempts = int(await self.redis.hget(self.state_key, "half_open_attempts") or "0")
            if attempts < self.recovery_threshold:
                return True
            return False

        return False

    async def record_success(self):
        state = await self.redis.hget(self.state_key, "state")

        if state == "half_open":
            success_count = await self.redis.hincrby(self.state_key, "success_count", 1)
            await self.redis.hincrby(self.state_key, "half_open_attempts", 1)

            if success_count >= self.recovery_threshold:
                # Recovery: close the circuit
                await self.redis.hset(self.state_key, mapping={
                    "state": "closed",
                    "failure_count": "0",
                    "success_count": "0",
                })
                await self.redis.delete(self.halfopen_key)
        elif state == "closed" or state is None:
            # Reset failure count on success
            await self.redis.hset(self.state_key, "failure_count", "0")

    async def record_failure(self):
        state = await self.redis.hget(self.state_key, "state")

        if state == "half_open":
            # Probe failed: reopen circuit
            await self.redis.hset(self.state_key, mapping={
                "state": "open",
                "opened_at": datetime.utcnow().isoformat(),
            })
            await self.redis.delete(self.halfopen_key)
            # Reset cooldown timer
            await self.redis.set(self.halfopen_key, "1", ex=self.cooldown_seconds)
            # Immediately delete to block probes during cooldown; the SET+NX in can_execute handles gating
            await self.redis.delete(self.halfopen_key)
        else:
            failure_count = await self.redis.hincrby(self.state_key, "failure_count", 1)
            await self.redis.hset(self.state_key, "last_failure_at", datetime.utcnow().isoformat())

            if failure_count >= self.failure_threshold:
                await self.redis.hset(self.state_key, mapping={
                    "state": "open",
                    "opened_at": datetime.utcnow().isoformat(),
                })


# Usage
identity_cb = RedisCircuitBreaker(redis, "identity-service", "check-permission")

async def check_permission_with_cb(user_id: str, resource: str, action: str) -> bool:
    if not await identity_cb.can_execute():
        # Circuit open: fall back to cached permission
        cached = await redis.get(f"a2tw:perm:check:{user_id}:{resource}:{action}")
        if cached is not None:
            return cached == "1"
        # No cache: default deny (fail-closed for security)
        return False

    try:
        result = await identity_service.check_permission(user_id, resource, action)
        await identity_cb.record_success()
        return result
    except Exception:
        await identity_cb.record_failure()
        # Fall back to cache
        cached = await redis.get(f"a2tw:perm:check:{user_id}:{resource}:{action}")
        if cached is not None:
            return cached == "1"
        return False  # fail-closed
```

### 8.5 Circuit Breaker Configuration

| Service | Endpoint | Failure Threshold | Recovery Threshold | Cooldown |
|---------|----------|:-----------------:|:------------------:|:--------:|
| Identity Service | check-permission | 5 | 3 | 30s |
| Identity Service | get-user | 5 | 3 | 30s |
| Guardrail Service | evaluate | 3 | 2 | 60s |
| Bedrock | converse | 3 | 2 | 60s |
| AgentCore Gateway | tool-invoke | 5 | 3 | 30s |

---

## 9. Session Management

### 9.1 Session Data Structure

User sessions are stored as Redis HASHes, enabling individual field reads/updates without deserializing the entire session.

```
a2tw:sess:data:{sessionId}
    HASH:
    ┌─────────────────────┬──────────────────────────────────┐
    │ Field               │ Value                            │
    ├─────────────────────┼──────────────────────────────────┤
    │ user_id             │ user-550e8400-...                │
    │ email               │ jane@corp.com                    │
    │ name                │ Jane Smith                       │
    │ role                │ user                             │
    │ role_id             │ role-001                         │
    │ department          │ Data Engineering                 │
    │ cognito_sub         │ sub-abc123                       │
    │ login_at            │ 2026-04-11T09:00:00Z             │
    │ last_active_at      │ 2026-04-11T10:30:00Z             │
    │ ip_address          │ 10.0.10.5                        │
    │ user_agent          │ Mozilla/5.0...                   │
    │ mfa_verified        │ true                             │
    │ idp                 │ corporate-okta                   │
    │ workspace_id        │ ws-001 (last active workspace)   │
    │ csrf_token          │ tok-xyz789                       │
    └─────────────────────┴──────────────────────────────────┘
    TTL: 24 hours from creation (extended on activity)

a2tw:sess:user:{userId}
    SET of active session IDs:
    { "sess-abc123", "sess-def456" }
    TTL: 24 hours
```

### 9.2 Session Lifecycle

```python
async def create_session(cognito_claims: dict, ip: str, user_agent: str) -> str:
    session_id = f"sess-{uuid.uuid4()}"
    user_id = cognito_claims["sub"]

    # Fetch user details from Identity Service (or cache)
    user = await get_with_cache(
        f"a2tw:perm:roles:{user_id}",
        60,
        lambda: identity_repo.get_user(user_id),
    )

    session_data = {
        "user_id": user_id,
        "email": cognito_claims.get("email", ""),
        "name": user.get("name", ""),
        "role": user.get("role_name", "user"),
        "role_id": user.get("role_id", ""),
        "department": user.get("department", ""),
        "cognito_sub": cognito_claims["sub"],
        "login_at": datetime.utcnow().isoformat(),
        "last_active_at": datetime.utcnow().isoformat(),
        "ip_address": ip,
        "user_agent": user_agent,
        "mfa_verified": str(cognito_claims.get("mfa_verified", False)).lower(),
        "idp": cognito_claims.get("idp", "cognito"),
        "workspace_id": "",
        "csrf_token": secrets.token_urlsafe(32),
    }

    async with redis.pipeline(transaction=True) as pipe:
        pipe.hset(f"a2tw:sess:data:{session_id}", mapping=session_data)
        pipe.expire(f"a2tw:sess:data:{session_id}", 86400)  # 24h
        pipe.sadd(f"a2tw:sess:user:{user_id}", session_id)
        pipe.expire(f"a2tw:sess:user:{user_id}", 86400)
        await pipe.execute()

    return session_id


async def touch_session(session_id: str):
    """Extend session TTL and update last_active_at on every request."""
    async with redis.pipeline(transaction=False) as pipe:
        pipe.hset(f"a2tw:sess:data:{session_id}", "last_active_at", datetime.utcnow().isoformat())
        pipe.expire(f"a2tw:sess:data:{session_id}", 86400)
        await pipe.execute()


async def destroy_session(session_id: str):
    """Explicit logout."""
    user_id = await redis.hget(f"a2tw:sess:data:{session_id}", "user_id")
    async with redis.pipeline(transaction=True) as pipe:
        pipe.delete(f"a2tw:sess:data:{session_id}")
        if user_id:
            pipe.srem(f"a2tw:sess:user:{user_id}", session_id)
        await pipe.execute()


async def destroy_all_sessions(user_id: str):
    """Force logout all sessions for a user (admin action)."""
    session_ids = await redis.smembers(f"a2tw:sess:user:{user_id}")
    async with redis.pipeline(transaction=True) as pipe:
        for sid in session_ids:
            pipe.delete(f"a2tw:sess:data:{sid}")
        pipe.delete(f"a2tw:sess:user:{user_id}")
        await pipe.execute()
```

### 9.3 Session Validation on Every Request

```python
async def validate_session(session_id: str) -> Optional[dict]:
    """Called by middleware on every authenticated request."""
    session = await redis.hgetall(f"a2tw:sess:data:{session_id}")
    if not session:
        return None  # Session expired or invalidated

    # Extend TTL (sliding expiration)
    await touch_session(session_id)

    return session
```

---

## 10. Memory Estimation

### 10.1 Per-User Memory Footprint

| Key Category | Keys per User | Avg Size per Key | Total per User |
|:------------|:------------:|:----------------:|:--------------:|
| Permission checks (`perm:check`) | ~20 (common resource:action pairs) | 50 bytes (key + value + overhead) | 1,000 bytes |
| Role cache (`perm:roles`) | 1 | 300 bytes | 300 bytes |
| Quota usage/limit (`quota`) | ~6 (3 quota types x usage + limit) | 60 bytes | 360 bytes |
| Rate-limit windows (`rate:window`) | ~5 (active endpoints) | 2,000 bytes (avg 30 entries per window) | 10,000 bytes |
| Session data (`sess:data`) | 1-2 sessions | 600 bytes | 1,200 bytes |
| Session index (`sess:user`) | 1 | 150 bytes | 150 bytes |
| Dashboard snapshot (`dash:snap`) | 1 | 2,500 bytes | 2,500 bytes |
| Budget counters (`budget:counter`) | 4 (user tokens + cost, workspace tokens + cost) | 50 bytes | 200 bytes |
| Budget limit (`budget:limit`) | 1 | 250 bytes | 250 bytes |
| Cost rollup cache (`cost:rollup`) | 1 | 2,500 bytes | 2,500 bytes |
| Cost trend cache (`cost:trend`) | 1 | 3,500 bytes | 3,500 bytes |
| Audit level (`audit:level`) | 1 | 50 bytes | 50 bytes |
| Resource discovery (`res:discover`) | ~2 credentials | 5,500 bytes | 11,000 bytes |
| **Total per user** | | | **~33,010 bytes (~32 KB)** |

### 10.2 Shared (Non-Per-User) Keys

| Key Category | Count | Avg Size | Total |
|:------------|:-----:|:--------:|:-----:|
| Guardrail configs (`guard:config`) | ~500 agents | 3 KB | 1.5 MB |
| Guardrail templates (`guard:template`) | ~20 templates | 2 KB | 40 KB |
| Role policies (`perm:policy`) | ~5 roles | 2 KB | 10 KB |
| Circuit breaker state (`cb:state`) | ~10 endpoints | 250 bytes | 2.5 KB |
| Admin dashboard (`dash:admin:overview`) | 1 | 1 KB | 1 KB |
| Top consumers (`cost:admin:top-consumers`) | 1 | 1 KB | 1 KB |
| Audit level global/dept (`audit:level:global`, `dept:*`) | ~12 | 50 bytes | 600 bytes |
| Copilot context (`copilot:ctx`) | ~100 active users | 5 KB | 500 KB |
| System metrics (`dash:system:*:*`) | ~500 (50 systems x 10 metrics) | 50 bytes | 25 KB |
| **Total shared** | | | **~2.1 MB** |

### 10.3 Total Memory Estimates

| Scale | Per-User Memory | Shared Memory | Total Working Set | Redis Overhead (2x) | Recommended Instance |
|:------|:---------------:|:-------------:|:-----------------:|:-------------------:|:-------------------:|
| 100 users | 3.2 MB | 2.1 MB | 5.3 MB | 10.6 MB | r7g.medium (6.38 GB) |
| 500 users | 16.0 MB | 2.1 MB | 18.1 MB | 36.2 MB | r7g.medium (6.38 GB) |
| 1000 users | 32.0 MB | 2.1 MB | 34.1 MB | 68.2 MB | r7g.medium (6.38 GB) |

**Note**: Redis overhead factor of 2x accounts for internal data structures, fragmentation, and key metadata. Even at 1000 users, the total memory is well under 100 MB -- a single r7g.medium node (6.38 GB) provides 90x headroom.

The instance is sized for **throughput (connections and commands/second)**, not memory. A r7g.medium handles ~100,000 commands/second, which is sufficient up to ~500 users. Beyond that, upgrade to r7g.large for higher network bandwidth and connection capacity.

### 10.4 Memory Growth Projection

```
Memory usage vs. user count:

  100 MB ┤
         │
   80 MB ┤                                            ╭──── 2000 users
         │                                     ╭──────╯
   60 MB ┤                              ╭──────╯
         │                       ╭──────╯
   40 MB ┤                ╭──────╯
         │         ╭──────╯
   20 MB ┤  ╭──────╯
         │──╯
    0 MB ┤
         ┴───────┬───────┬───────┬───────┬───────┬────
               100     500    1000    1500    2000

Linear growth: ~32 KB per additional user + ~2 MB fixed overhead.
r7g.medium (6.38 GB) supports up to ~200,000 users by memory alone.
```

---

## 11. Eviction Policy

### 11.1 The Problem

Redis has a single eviction policy per instance. We have two categories of data with conflicting requirements:

| Category | Keys | Eviction Behavior |
|:---------|:-----|:-----------------|
| **Cache keys** (permission, guardrail, dashboard, discovery, cost rollup) | Reconstructable from primary stores | Can be evicted safely -- causes a cache miss, not data loss |
| **Counter keys** (budget counters, rate-limit windows) | Represent real-time state; loss means inaccurate budget tracking or rate-limit reset | Should NOT be evicted -- data loss until next reconciliation |

### 11.2 Solution: Key Prefix-Based Separation

We use a **single Redis instance** with `allkeys-lru` eviction policy, but design counter keys to never reach eviction conditions:

**Strategy 1: Counter keys have explicit TTLs aligned with their lifecycle.**

- Budget counters: TTL = end of billing period + 48h (auto-expire, never accumulate indefinitely).
- Rate-limit windows: TTL = window size + 10s buffer.

This means counter keys naturally expire and do not grow without bound.

**Strategy 2: Memory headroom.**

At 1000 users, our total working set is ~68 MB. The smallest recommended instance (r7g.medium, 6.38 GB) provides 90x headroom. Eviction should never trigger under normal operation.

**Strategy 3: Memory alarm before eviction.**

CloudWatch alarm on `BytesUsedForCache` at 70% of `maxmemory`:

```python
# CDK alarm definition
redis_memory_alarm = cloudwatch.Alarm(
    self, "RedisMemoryAlarm",
    metric=elasticache_node.metric("BytesUsedForCache"),
    threshold=0.7 * max_memory_bytes,
    evaluation_periods=3,
    datapoints_to_alarm=3,
    comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
    alarm_description="Redis memory usage exceeds 70% -- investigate before eviction starts",
)
```

### 11.3 Eviction Configuration

```
# redis.conf (applied via ElastiCache parameter group)
maxmemory-policy allkeys-lru
```

Why `allkeys-lru` and not `volatile-lru` (only evict keys with TTL):
- All our cache keys have TTLs, so `volatile-lru` would work.
- But `allkeys-lru` is safer: if we accidentally create a key without TTL, it can still be evicted rather than causing memory pressure.
- Circuit breaker state keys deliberately have no TTL (they are managed programmatically). Under `allkeys-lru`, they could technically be evicted under extreme memory pressure, but this is acceptable: circuit breaker state is quickly reconstructed (defaults to `closed`).

### 11.4 Key Expiration Hygiene

To prevent stale keys from accumulating:

| Rule | Implementation |
|:-----|:-------------|
| Every key MUST have a TTL | Enforced in the `get_with_cache` helper and all direct SETEX calls |
| No bare SET without EX/PX | Code review rule; linting check on Redis calls |
| Counter keys have lifecycle TTLs | Budget: period + 48h. Rate-limit: window + 10s. |
| Circuit breaker keys are few and fixed | ~10 keys total, managed by CB logic, ~200 bytes each |
| Orphan key detection | Weekly scheduled task: SCAN for keys without TTL, alert on any found |

```python
# Orphan key detection (weekly Lambda)
async def detect_orphan_keys():
    orphan_count = 0
    async for key in redis.scan_iter("a2tw:*"):
        ttl = await redis.ttl(key)
        if ttl == -1:  # No expiry set
            # Check if it's an expected no-TTL key (circuit breakers)
            if not key.startswith("a2tw:cb:"):
                orphan_count += 1
                logger.warning(f"Orphan key (no TTL): {key}")

    if orphan_count > 0:
        await cloudwatch.put_metric_data(
            Namespace="A2TW/Redis",
            MetricData=[{
                "MetricName": "OrphanKeys",
                "Value": orphan_count,
                "Unit": "Count",
            }]
        )
```

---

## 12. Redis Deployment Configuration

### 12.1 ElastiCache Configuration

| Parameter | Value | Rationale |
|:----------|:------|:----------|
| Engine | Redis 7.x | Latest stable with Lua 5.1, RESP3 support |
| Node type | r7g.medium (launch) | Graviton3, 6.38 GB RAM, sufficient for <1000 users |
| Cluster mode | Disabled (single shard) | Total data <100 MB; no need for sharding |
| Multi-AZ | Enabled (1 replica) | Automatic failover for high availability |
| Encryption in transit | Enabled (TLS) | Mandatory for security compliance |
| Encryption at rest | Enabled (KMS) | Mandatory for security compliance |
| Auth | Redis AUTH token (from Secrets Manager) | Service-to-Redis authentication |
| Backup | Daily snapshot, 7-day retention | For disaster recovery (not strictly needed since data is reconstructable) |
| Maintenance window | Sunday 03:00-04:00 UTC | Low-traffic period |
| Parameter group | Custom (maxmemory-policy: allkeys-lru) | Eviction policy |

### 12.2 Connection Security

```python
# All services connect via TLS with AUTH
redis_client = redis.asyncio.Redis(
    host="a2tw-cache.xxxxx.use1.cache.amazonaws.com",
    port=6379,
    ssl=True,
    ssl_cert_reqs="required",
    ssl_ca_certs="/etc/ssl/certs/ca-certificates.crt",
    password=get_secret("a2tw/redis-auth-token"),
    decode_responses=True,
    max_connections=20,
    socket_timeout=2,
    socket_connect_timeout=2,
    retry_on_timeout=True,
    health_check_interval=30,
)
```

### 12.3 Monitoring

| Metric | Alarm Threshold | Action |
|:-------|:---------------|:------|
| `BytesUsedForCache` | > 70% maxmemory | Investigate, consider instance upgrade |
| `CurrConnections` | > 80% maxclients | Investigate connection leaks, consider upgrade |
| `EngineCPUUtilization` | > 70% sustained 5min | Consider instance upgrade |
| `CacheHitRate` | < 80% sustained 15min | Investigate: TTLs too short? Access patterns changed? |
| `Evictions` | > 0 sustained 5min | Investigate: unexpected memory growth |
| `ReplicationLag` | > 1 second sustained 5min | Network issue or replica overload |
| `CommandsProcessed` | Baseline + 3 sigma | Anomalous traffic (possible attack or runaway loop) |
