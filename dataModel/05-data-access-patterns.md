# Data Access Patterns — Developer Guide

This document explains how to use the unified data-access layer (DAL) in service code.  It covers the UnitOfWork pattern, repository queries, caching, DynamoDB access, and cross-service transaction strategies.

---

## 1. UnitOfWork in a FastAPI Endpoint

Every request gets a `UnitOfWork` that scopes a single database transaction.  Repositories are obtained from the UoW and share the same underlying `AsyncSession`.

```python
from fastapi import APIRouter, Depends
from uuid import UUID

from unified_dal.uow import UnitOfWork, get_uow

router = APIRouter()


@router.post("/api/v1/agents")
async def create_agent(
    payload: AgentCreateRequest,
    uow: UnitOfWork = Depends(get_uow),
):
    """Create an agent after checking the user's quota."""
    async with uow:
        # 1. Check quota
        current, limit = await uow.quotas.check_quota(
            payload.user_id, "agents"
        )
        if current >= limit:
            raise HTTPException(429, "Agent quota exceeded")

        # 2. Create the agent
        agent = await uow.agents.create(payload.dict())

        # 3. Increment quota usage
        await uow.quotas.increment_usage(payload.user_id, "agents", 1)

        # 4. Commit (implicit on exiting `async with` without error)
        await uow.commit()

    return agent
```

Key points:
- `async with uow` opens the transaction.
- `uow.commit()` flushes and commits.  If an exception propagates, the context manager rolls back automatically.
- Each property on `UnitOfWork` (e.g. `uow.agents`, `uow.quotas`) lazily instantiates the matching repository, passing the shared session.

---

## 2. Repository CRUD + Domain Queries

Every repository extends `BaseRepository[T]` which provides seven generic methods:

| Method | Signature | Description |
|--------|-----------|-------------|
| `get_by_id` | `(id: UUID) -> T \| None` | Single-row lookup by PK |
| `get_all` | `(offset, limit) -> list[T]` | Paginated listing |
| `create` | `(data: dict) -> T` | Insert one row |
| `update` | `(id: UUID, data: dict) -> T` | Partial update |
| `delete` | `(id: UUID) -> None` | Hard delete |
| `count` | `() -> int` | Total row count |
| `exists` | `(id: UUID) -> bool` | Existence check |

Domain-specific methods are layered on top.  Examples:

```python
# Search the skill marketplace with filters
skills = await uow.skills.search(
    category="code_execution",
    role_type="software_engineer",
    status="published",
    query_str="csv parser",
    offset=0,
    limit=20,
)

# Get an agent with its skill bindings eagerly loaded
agent = await uow.agents.get_with_skills(agent_id)
for binding in agent.skill_bindings:
    print(binding.skill_id)

# Atomically replace MOB membership
await uow.mob_members.set_members(
    mob_id,
    agent_ids=[agent_a.id, agent_b.id],
    roles={agent_a.id: "supervisor", agent_b.id: "executor"},
)

# Resolve effective audit level (global -> dept -> user)
level = await uow.audit_configs.resolve_effective_level(user_id)
```

---

## 3. Cache-Aside Pattern with CachedRepository

For hot-path reads (permission checks, guardrail configs), wrap a repository in `CachedRepository` so that reads hit Redis first and only fall through to PostgreSQL on a cache miss.

```python
from unified_dal.cache import CacheManager, CachedRepository

cache = CacheManager(redis_url="redis://cache:6379/0")

# Wrap any repository
cached_guardrails = CachedRepository(
    inner=uow.guardrail_configs,
    cache=cache,
    prefix="guardrail",
    ttl_seconds=60,
)

# Reads check Redis first
config = await cached_guardrails.get_by_id(config_id)

# Writes go through to PostgreSQL and then invalidate the cache entry
await cached_guardrails.update(config_id, {"rules": new_rules})
```

### Invalidation rules

| Event | Action |
|-------|--------|
| Write through `CachedRepository` | Automatic `cache.delete(key)` after DB write |
| Role or permission change | Publish `RoleChanged` event; subscriber calls `cache.invalidate_pattern("perm:{user_id}:*")` |
| Circuit breaker open | Cache switches to stale-read mode (extended 5-min TTL) |

---

## 4. DynamoManager for Append-Only Writes

Workspace global memory and audit events use DynamoDB for high write throughput.  Use `DynamoManager` for these tables.

```python
from unified_dal.dynamo import DynamoManager

dynamo = DynamoManager(table_name="workspace-memory")

# Write a versioned memory entry with optimistic concurrency
await dynamo.put_item(
    pk=f"{workspace_id}#progress",
    sk=next_version,
    data={"stage": "analysis", "percent": 42},
    condition="attribute_not_exists(sk)",  # prevent overwrite
)

# Read the latest version
item = await dynamo.get_latest(
    pk=f"{workspace_id}#progress",
)

# Query all versions (for timeline visualization)
history = await dynamo.query(
    pk=f"{workspace_id}#progress",
    scan_forward=False,  # newest first
    limit=50,
)
```

DynamoDB tables follow the single-table design documented in `18-data-model.md`, section 3.

---

## 5. CacheManager for Rate Limiting and Circuit Breakers

Redis is used beyond simple caching.  `CacheManager` exposes primitives for rate-limit counters and circuit-breaker state.

### Rate-limit counter

```python
# Sliding-window rate limit: 60 calls per minute
allowed = await cache.rate_limit_check(
    key=f"rate:{user_id}:generate",
    max_calls=60,
    window_seconds=60,
)
if not allowed:
    raise HTTPException(429, "Rate limit exceeded")
```

### Circuit-breaker state

```python
from unified_dal.cache import CircuitState

# Read circuit state for the Identity Service
state = await cache.get_circuit_state("identity_service")

if state == CircuitState.OPEN:
    # Fall back to stale cache for permission checks
    perms = await cache.get_stale("perm:{user_id}:{resource}:{action}")
else:
    perms = await identity_client.authorize(user_id, resource, action)
    await cache.set("perm:{user_id}:{resource}:{action}", perms, ttl=60)
```

---

## 6. Transaction Patterns

### 6.1 Single-Service Transactions

The UnitOfWork wraps a single PostgreSQL transaction.  All repository calls within one `async with uow:` block share the same session and commit or roll back atomically.

```python
async with uow:
    agent = await uow.agents.create(agent_data)
    await uow.agent_harness.upsert(agent.id, harness_data)
    await uow.quotas.increment_usage(user_id, "agents", 1)
    await uow.commit()
    # All three writes succeed or none do.
```

### 6.2 Cross-Service Compensation via Events

Cross-schema FK references are resolved at the application layer (no database-level cross-schema joins).  When a workflow spans multiple services, use the **saga / compensation** pattern:

```
1. Workspace Service:  create workspace  (local tx)
2. Publish:            WorkspaceCreated event
3. MOB Service:        receives event, validates MOB assignments
4. Identity Service:   receives event, increments workspace quota

On failure at step 3:
5. MOB Service:        publishes MOBAssignmentFailed event
6. Workspace Service:  receives compensation event, marks workspace as "error"
7. Identity Service:   receives compensation event, decrements quota
```

**Rules for cross-service operations:**

- Each service commits its local transaction independently.
- State changes are communicated via EventBridge events.
- Every action that can fail must have a compensating action.
- Events are idempotent (use `event_id` deduplication on consumers).
- Services should tolerate eventual consistency (seconds, not milliseconds).

---

## 7. Common Pitfalls

### N+1 Queries

**Problem:** Looping over a list and issuing one query per item.

```python
# BAD: N+1
mobs = await uow.mobs.get_by_user(user_id)
for mob in mobs:
    members = await uow.mob_members.get_members(mob.id)  # 1 query per MOB
```

**Fix:** Use batch-fetch or eager-load methods.

```python
# GOOD: eager load
mob = await uow.mobs.get_with_members(mob_id)
# -- or batch fetch --
agents = await uow.agents.get_by_ids([m.agent_id for m in members])
```

### Cross-Schema Joins

**Problem:** Writing a SQLAlchemy query that joins tables from two schemas.

```python
# BAD: cross-schema join (will fail or create coupling)
stmt = select(Agent).join(User, Agent.user_id == User.id)
```

**Fix:** Query each schema independently and merge in Python.

```python
# GOOD: two queries, merge in application code
agent = await uow.agents.get_by_id(agent_id)
user = await identity_client.get_user(agent.user_id)
```

### Stale Cache

**Problem:** Reading cached data after a write without invalidation.

```python
# BAD: read returns stale data
await uow.guardrail_configs.update(config_id, new_rules)
await uow.commit()
config = await cached_guardrails.get_by_id(config_id)  # still old!
```

**Fix:** Always write through the `CachedRepository` wrapper, or explicitly invalidate.

```python
# GOOD: CachedRepository invalidates on write
await cached_guardrails.update(config_id, new_rules)
```

### Forgetting to Commit

**Problem:** Exiting the UoW context without calling `commit()`.

```python
# BAD: changes are silently rolled back
async with uow:
    await uow.agents.create(data)
    # forgot uow.commit()
```

**Fix:** Always call `await uow.commit()` before exiting the `async with` block.  Treat the absence of `commit()` as an intentional rollback.

### Large IN Clauses

**Problem:** Passing thousands of IDs to `.in_()`.

```python
# BAD: 10,000 IDs in a single IN clause
agents = await uow.agents.get_by_ids(huge_list)
```

**Fix:** Batch large lists into chunks of ~500 and union the results.

```python
# GOOD: chunked fetching
from itertools import batched  # Python 3.12+

all_agents = []
for chunk in batched(huge_list, 500):
    all_agents.extend(await uow.agents.get_by_ids(list(chunk)))
```

### Mixing Sync and Async Sessions

**Problem:** Using `Session` (sync) instead of `AsyncSession` in an async endpoint.

**Fix:** The DAL is 100% async.  Always use `AsyncSession` and `await` every database call.  Never call `session.execute(...)` without `await`.
