# Database Technology Selection Rationale

## 1. Decision Matrix

Agent2TheWorld uses polyglot persistence: three primary data stores chosen to match the access patterns, consistency requirements, and cost profiles of each data category. The following matrix scores each technology (1-5, higher is better) across the key decision criteria.

### 1.1 Relational Configuration Data (Users, Agents, Skills, MOBs, Workspaces, Guardrails)

| Criteria | Aurora PostgreSQL | DynamoDB | ElastiCache Redis |
|----------|:-:|:-:|:-:|
| Consistency (ACID, referential integrity) | **5** | 3 | 1 |
| Query Flexibility (joins, filters, full-text) | **5** | 2 | 1 |
| Cost at 100 users | **4** (Serverless v2 scales to 0.5 ACU) | 4 | 3 |
| Cost at 1000 users | **4** | 4 | 3 |
| Operational Complexity | 3 | **5** | 4 |
| Scalability Ceiling | 4 | **5** | 3 |
| **Total** | **25** | 23 | 15 |

**Winner: Aurora PostgreSQL** -- configuration data requires transactional integrity, complex filtered queries, and relational joins.

### 1.2 High-Throughput Append/Counter Workloads (Audit, Metering, Deployments, Notifications)

| Criteria | Aurora PostgreSQL | DynamoDB | ElastiCache Redis |
|----------|:-:|:-:|:-:|
| Consistency (eventual OK for append) | 5 | **4** (eventual/strong selectable) | 2 |
| Query Flexibility | 5 | 3 | 1 |
| Cost at 100 users | 3 | **5** (on-demand, pay per request) | 3 |
| Cost at 1000 users | 2 | **5** | 3 |
| Operational Complexity | 3 | **5** (fully managed, zero admin) | 4 |
| Scalability Ceiling | 3 | **5** (effectively unlimited) | 2 |
| **Total** | 21 | **27** | 15 |

**Winner: DynamoDB** -- append-heavy workloads with predictable key-based access patterns benefit from DynamoDB's unlimited throughput ceiling and zero-ops management.

### 1.3 Ephemeral / Low-Latency Data (Permission Cache, Rate Limits, Session Data, Token Counters)

| Criteria | Aurora PostgreSQL | DynamoDB | ElastiCache Redis |
|----------|:-:|:-:|:-:|
| Consistency (cache = eventual is fine) | 5 | 4 | **3** (sufficient) |
| Query Flexibility | 5 | 3 | **4** (rich data structures) |
| Cost at 100 users | 3 | 4 | **4** (single r7g.medium) |
| Cost at 1000 users | 2 | 3 | **4** |
| Operational Complexity | 3 | 5 | **4** |
| Scalability Ceiling | 3 | 5 | **3** (cluster mode) |
| Read Latency (critical for caching) | 2 (1-5ms) | 3 (<10ms) | **5** (<1ms) |
| **Total** | 23 | 27 | **27** |

**Winner: ElastiCache Redis** -- sub-millisecond reads are essential for permission checks that execute on every API request. Redis's native data structures (sorted sets for rate limiting, hashes for sessions, atomic INCRBY for counters) match the access patterns exactly.

---

## 2. Why Aurora PostgreSQL Serverless v2 for Relational Data

### 2.1 ACID Guarantees for Configuration Data

Platform configuration data -- users, roles, agents, skills, MOBs, workspaces, guardrails -- is the **source of truth** for the entire system. When an admin changes a role's permissions, that change must be immediately consistent across all subsequent reads. When a skill version is promoted and bound to an agent in a single transaction, both writes must succeed or both must fail.

PostgreSQL provides full ACID compliance:
- **Atomicity**: multi-table operations (create agent + bind skills + attach guardrails) commit or roll back as a unit.
- **Consistency**: CHECK constraints, NOT NULL, UNIQUE indexes, and domain-specific validation functions enforce data integrity at the database level.
- **Isolation**: `READ COMMITTED` default prevents dirty reads; `SERIALIZABLE` available for critical sections (e.g., quota enforcement).
- **Durability**: Aurora's 6-way replication across 3 AZs guarantees zero data loss.

### 2.2 Complex Query Support

Platform services require expressive queries that DynamoDB cannot efficiently support:

| Query Pattern | Example | PostgreSQL Capability |
|---------------|---------|----------------------|
| Filtered lists with pagination | "All agents owned by user X in status READY, sorted by updated_at" | WHERE + ORDER BY + LIMIT/OFFSET (keyset pagination) |
| Cross-entity lookups | "All skills bound to agents in workspace W" | Application-level join via UUIDs (schema-per-service, no DB-level FK) |
| Full-text search | "Search agents by name or description containing 'data pipeline'" | `tsvector` + `tsquery` with GIN index |
| Aggregate dashboards | "Count of agents by status per workspace" | GROUP BY + COUNT with index-only scans |
| JSON field queries | "Guardrail configs where rules->>'max_tokens' > 1000" | JSONB operators with GIN index |
| Temporal queries | "All skill versions created in the last 7 days" | btree index on `created_at` timestamp columns |

### 2.3 JSON/JSONB for Flexible Configurations

Many entities contain semi-structured configuration blocks that evolve over time:

- `agent_harness.input_spec` -- JSON schema for agent input validation
- `agent_harness.boundaries` -- behavioral boundary definitions
- `guardrail_config.rules` -- array of rule objects with varying structure
- `workspace_memory_config` -- flexible memory configuration
- `mob_harness` -- orchestration configuration

PostgreSQL JSONB provides:
- Binary storage with efficient read access (no re-parsing)
- GIN indexes for fast containment queries (`@>`, `?`, `?|`)
- JSON path expressions for deep field extraction
- Partial updates via `jsonb_set()` without full document replacement
- Schema validation via CHECK constraints on JSONB content

This eliminates the need for a separate document store (MongoDB) while maintaining the relational model for structured fields.

### 2.4 Serverless v2 Auto-Scaling

Aurora Serverless v2 scales capacity in fine-grained increments from 0.5 ACU to 64 ACU:

| Metric | Value |
|--------|-------|
| Minimum capacity | 0.5 ACU (1 GB RAM) |
| Maximum capacity | 64 ACU (128 GB RAM) |
| Scaling increment | 0.5 ACU |
| Scale-up response | Seconds (not minutes) |
| Scale-down response | 15 minutes after load drops |
| Storage auto-scaling | 10 GB to 128 TB |

This matches our workload profile: low baseline during off-hours (0.5-1 ACU), moderate during business hours (2-4 ACU), occasional spikes during system generation or bulk operations (8-16 ACU).

### 2.5 Schema-Per-Service Isolation

Each microservice owns its own schema within a shared Aurora cluster:

```
Aurora Cluster
  ├── identity   (Identity & Access Service)
  ├── agents     (Agent Management Service)
  ├── skills     (Skill Registry Service)
  ├── mobs       (MOB Orchestration Service)
  ├── workspaces (Workspace Service)
  ├── generator  (System Generator Service)
  ├── guardrails (Guardrail Service)
  ├── knowledge  (Knowledge Base Service)
  └── governance (Admin & Governance Service)
```

Benefits:
- **Logical isolation**: services cannot accidentally read/write another service's tables.
- **Independent migrations**: each service runs its own Alembic migration chain.
- **Shared infrastructure**: one Aurora cluster to manage, one connection endpoint, one set of backups.
- **Cost efficiency**: one Serverless v2 cluster is dramatically cheaper than 9 separate Aurora instances.

Cross-schema references use UUID foreign keys resolved at the application layer. No DB-level cross-schema FK constraints are created, preserving service independence.

---

## 3. Why DynamoDB for High-Throughput Workloads

### 3.1 Append-Only Audit Trail

The Centralized Audit Platform ingests up to 3M events/day at 1000 users. Audit records are **write-once, read-many** -- never updated or deleted (WORM compliance). DynamoDB's append model is ideal:

- Partition key `resource_type#resource_id` distributes writes across partitions.
- Sort key `timestamp` enables efficient time-range queries per resource.
- On-demand capacity absorbs burst ingestion without capacity planning.
- TTL enables automatic cleanup of DynamoDB hot copies (source of truth is S3).

### 3.2 Atomic Metering Counters

Cost Intelligence requires atomic increment operations on counters that handle concurrent writes from multiple Lambda invocations:

```
UpdateItem(
    Key = { pk: "user#user-001#2026-04", sk: "total" },
    UpdateExpression = "ADD tokens_in :tin, tokens_out :tout, cost_cents :c, invocations :one",
    ExpressionAttributeValues = { ":tin": 1200, ":tout": 800, ":c": 156, ":one": 1 }
)
```

DynamoDB's `ADD` operation is **natively atomic** -- no read-modify-write cycle, no optimistic locking needed. This guarantees accurate aggregation even under high concurrent write load from the metering pipeline.

### 3.3 Deployment State (Write-Heavy)

Deployment workflows produce rapid state transitions:

```
QUEUED → BUILDING → CONFIGURING_AGENTCORE → DEPLOYING → RUNNING
```

Each transition writes a new deployment-version record and updates the deployment status. DynamoDB handles this write-heavy pattern with:
- Single-digit-ms writes for state updates
- Conditional writes for state machine transitions (`SET status = :new IF status = :expected`)
- No lock contention (partition-level isolation)

### 3.4 Notification Feed (User-Partitioned)

Notifications are partitioned by `user_id` (partition key) and sorted by `notification_id` (ULID, which sorts chronologically). Each user's feed is isolated:
- Reads: "Get latest 20 notifications for user X" -- single partition query with `ScanIndexForward=false`, `Limit=20`.
- Writes: new notification appended -- single PutItem.
- No cross-user queries needed from the Notification Service.

### 3.5 On-Demand Capacity

All DynamoDB tables use **on-demand capacity mode**:
- No capacity planning or auto-scaling configuration required.
- Scales instantly to handle spikes (e.g., bulk deployment events, audit ingestion bursts).
- Pay per request: $1.25/million write request units, $0.25/million read request units.
- Ideal for unpredictable, bursty workloads characteristic of a platform with variable user activity.

### 3.6 TTL for Auto-Cleanup

Several tables benefit from automatic expiration:
- `notifications`: TTL after 90 days (users rarely read old notifications).
- `monitoring-metrics`: TTL after 30 days (CloudWatch is the long-term store).
- `audit-events` (DynamoDB copy): TTL after 90 days (S3 data lake is the source of truth).
- `copilot-sessions`: TTL after 7 days (conversation history is ephemeral).

DynamoDB TTL deletes expired items at no cost, with no additional write capacity consumed.

---

## 4. Why ElastiCache Redis for Caching

### 4.1 Sub-Millisecond Permission Checks

Every API request executes a permission check:

```python
# Called on EVERY authenticated request
async def check_permission(user_id: str, resource: str, action: str) -> bool:
    cache_key = f"perm:{user_id}:{resource}:{action}"
    cached = await redis.get(cache_key)
    if cached is not None:
        return cached == "1"

    # Cache miss: query Identity Service (PostgreSQL)
    allowed = await identity_service.check_permission(user_id, resource, action)
    await redis.setex(cache_key, 60, "1" if allowed else "0")
    return allowed
```

At 100 users averaging 500 API calls/hour each, that is 50,000 permission checks/hour. At 1000 users, 500,000/hour. PostgreSQL can handle this, but at unnecessary cost and latency:

| Store | Permission Check Latency | Concurrent Check Throughput |
|-------|-------------------------|---------------------------|
| PostgreSQL | 2-5 ms | ~10,000/sec (single instance) |
| DynamoDB | 5-10 ms | ~50,000/sec (on-demand) |
| Redis | **0.1-0.5 ms** | **~100,000/sec** (single node) |

Redis is 10-50x faster for this pattern. The 60-second TTL ensures permission changes propagate within one minute.

### 4.2 Rate-Limit Sliding Windows

API rate limiting uses Redis sorted sets for a precise sliding window algorithm:

```
ZADD rate:{userId}:{endpoint} {timestamp} {requestId}
ZREMRANGEBYSCORE rate:{userId}:{endpoint} 0 {timestamp - window}
ZCARD rate:{userId}:{endpoint}
```

This pattern requires:
- Atomic multi-operation execution (MULTI/EXEC or Lua script)
- Sub-millisecond latency (rate check is on the hot path before every request)
- Automatic expiration of old entries

Redis sorted sets are purpose-built for this. Neither PostgreSQL nor DynamoDB can match this combination of atomicity, speed, and expressiveness.

### 4.3 Atomic Token Budget Counters

Token budget tracking requires atomic increments that must never lose counts:

```
INCRBY a2tw:budget:user:{userId}:2026-04:tokens {tokenCount}
INCRBY a2tw:budget:ws:{workspaceId}:2026-04:tokens {tokenCount}
```

Redis INCRBY is atomic and returns the new value, enabling immediate threshold checks:

```python
new_total = await redis.incrby(f"a2tw:budget:user:{user_id}:2026-04:tokens", token_count)
if new_total > budget_limit:
    await publish_budget_alert(user_id, new_total, budget_limit)
```

These counters are periodically synced to DynamoDB for durability (see Redis cache design doc for details).

### 4.4 Pub/Sub for Cache Invalidation

When a role's permissions change, all cached permission entries for affected users must be invalidated. Redis PUBLISH/SUBSCRIBE enables this:

```
# On role change:
PUBLISH cache:invalidate:permissions "role:{roleId}"

# All service instances subscribe:
SUBSCRIBE cache:invalidate:permissions
# → On message: delete all perm:* keys for users with that role
```

This is faster and more targeted than polling or TTL-based expiration alone.

### 4.5 Ephemeral by Design

All Redis data is **reconstructable** from the primary stores (PostgreSQL, DynamoDB). If Redis fails or is flushed:
- Permission checks fall through to PostgreSQL (higher latency, but correct).
- Rate limits reset (brief window of unrestricted access, acceptable).
- Session data can be re-fetched from Cognito.
- Dashboard snapshots rebuild from source services.

This means Redis requires no backup strategy, no replication for durability, and can be replaced/resized at will.

---

## 5. What NOT to Use

### 5.1 Why Not MongoDB

**Eliminated because PostgreSQL JSONB covers all document-store needs.**

| MongoDB Capability | PostgreSQL Equivalent |
|--------------------|-----------------------|
| Flexible document schema | JSONB columns with optional CHECK constraints |
| Document queries | JSONB operators (`->`, `->>`, `@>`, `?`) |
| Indexing on nested fields | GIN indexes on JSONB |
| Aggregation pipelines | SQL + JSONB functions + CTEs |
| Schema evolution | ALTER TABLE + JSONB fields (no migration for JSON changes) |

Adding MongoDB would introduce:
- A fourth data store to manage, monitor, and secure.
- Another connection pool per service.
- Team knowledge overhead (MongoDB query language + driver).
- Additional infrastructure cost (~$200/month minimum for a managed Atlas/DocumentDB instance).

The only scenario where MongoDB would be preferable is if we had **purely document-centric data** with no relational aspects. Our data model has strong relational structure (users own agents, agents bind skills, workspaces contain MOBs) with selective semi-structured fields -- exactly what PostgreSQL JSONB is designed for.

### 5.2 Why Not Aurora MySQL

**Eliminated because PostgreSQL has superior JSON support and richer extensions.**

| Capability | PostgreSQL | MySQL 8.x |
|-----------|-----------|-----------|
| JSON storage | JSONB (binary, indexed, partial update) | JSON (text-based, full rewrite on update) |
| JSON indexing | GIN index on any JSONB path | Generated columns + btree (manual, verbose) |
| Full-text search | Built-in `tsvector` + `tsquery` | FULLTEXT index (less flexible, InnoDB-only) |
| Array types | Native `integer[]`, `text[]` with GIN index | Not supported (use JSON or junction tables) |
| Extensions | pg_trgm (fuzzy search), pgcrypto, PostGIS, pg_stat_statements | Limited extension ecosystem |
| Partitioning | Declarative partitioning (range, list, hash) | Similar, but PostgreSQL's is more mature |
| UPSERT | `ON CONFLICT DO UPDATE` (elegant) | `ON DUPLICATE KEY UPDATE` (similar) |
| Enum types | Native CREATE TYPE ... AS ENUM | ENUM column type (less flexible to modify) |

Given that our schema uses JSONB extensively for configuration blocks, PostgreSQL is the clear choice.

### 5.3 Why Not ElastiCache Memcached

**Eliminated because Redis provides richer data structures needed for rate limiting and counters.**

| Capability | Redis | Memcached |
|-----------|-------|-----------|
| Data structures | STRING, HASH, LIST, SET, SORTED SET, STREAM | STRING only |
| Sliding window rate limiting | SORTED SET (ZADD/ZRANGEBYSCORE/ZCARD) | Not possible natively |
| Atomic counters with expiry | INCRBY + EXPIRE | INCR only (no composite operations) |
| Pub/Sub | Built-in PUBLISH/SUBSCRIBE | Not supported |
| Lua scripting | Full Lua scripting for atomic multi-step ops | Not supported |
| Persistence (optional) | RDB + AOF | None |
| Cluster mode | Redis Cluster (automatic sharding) | Client-side consistent hashing |

We need sorted sets (rate limiting), pub/sub (cache invalidation), and atomic multi-command operations (budget checks). Memcached cannot provide any of these.

---

## 6. Connection Pooling Strategy

### 6.1 PostgreSQL Connection Pool

Each service maintains its own async connection pool via **SQLAlchemy 2.0 async engine + asyncpg driver**:

```python
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

engine = create_async_engine(
    "postgresql+asyncpg://user:pass@aurora-endpoint:5432/a2tw",
    pool_size=10,          # steady-state connections
    max_overflow=10,       # burst capacity (total max = 20)
    pool_timeout=30,       # seconds to wait for a connection
    pool_recycle=3600,     # recycle connections every hour
    pool_pre_ping=True,    # verify connection health before use
    connect_args={
        "server_settings": {
            "search_path": "agents",  # schema isolation per service
            "statement_timeout": "5000",  # 5s query timeout
        }
    },
)

AsyncSession = async_sessionmaker(engine, expire_on_commit=False)
```

**Pool sizing per service:**

| Service | Min Pool | Max Pool | Rationale |
|---------|:--------:|:--------:|-----------|
| Identity & Access | 5 | 20 | Called on every request for auth |
| Core Domain (Agent + Skill + MOB + Workspace) | 10 | 30 | Highest query volume, 4 merged components |
| System Generator | 5 | 15 | Burst during generation, idle otherwise |
| Guardrail | 5 | 15 | Read-heavy guardrail config lookups |
| Audit & Governance | 3 | 10 | Low query rate, batch-oriented |

**Total max connections at peak**: 20 + 30 + 15 + 15 + 10 = **90 connections**

Aurora Serverless v2 supports up to 2000 connections at the default ACU range. With 90 max connections, we are well within limits even with multiple task replicas per service.

### 6.2 PgBouncer Consideration

At launch, PgBouncer is **not needed**:
- 90 max connections across all services is far below Aurora's connection limit.
- SQLAlchemy async pool already provides connection multiplexing within each service.
- Adding PgBouncer introduces another component to manage and a potential single point of failure.

**When to add PgBouncer**: if the total connection count across all service replicas exceeds 500 (e.g., after service extraction produces more independent services, each with its own pool). At that point, deploy PgBouncer as a sidecar container on each ECS task or as a shared RDS Proxy.

### 6.3 DynamoDB Connection Management

DynamoDB uses HTTPS connections via the AWS SDK. No traditional connection pool is needed, but we optimize for connection reuse:

```python
import boto3
from botocore.config import Config

# One session per service, reused across requests
dynamodb_config = Config(
    region_name="us-east-1",
    max_pool_connections=25,     # urllib3 connection pool size
    connect_timeout=5,
    read_timeout=10,
    retries={"max_attempts": 3, "mode": "adaptive"},
)

# Session created once at service startup
session = boto3.Session()
dynamodb = session.resource("dynamodb", config=dynamodb_config)
```

Key practices:
- **Single boto3 Session per service**: reuses underlying HTTP connections.
- **Adaptive retry mode**: handles throttling with exponential backoff.
- **Connection pool size of 25**: sufficient for concurrent DynamoDB operations per task.

### 6.4 Redis Connection Pool

```python
import redis.asyncio as redis

redis_pool = redis.ConnectionPool.from_url(
    "rediss://elasticache-endpoint:6379",  # TLS-enabled
    max_connections=20,
    decode_responses=True,
    socket_timeout=2,
    socket_connect_timeout=2,
    retry_on_timeout=True,
    health_check_interval=30,
)

redis_client = redis.Redis(connection_pool=redis_pool)
```

Each ECS task maintains up to 20 Redis connections. With 2-4 tasks per service and 9 services, worst case is ~720 connections. ElastiCache r7g.medium supports 65,000 connections.

---

## 7. Performance Targets

### 7.1 Latency Targets (Service Level Objectives)

| Store | Operation Type | p50 Target | p95 Target | p99 Target |
|-------|---------------|:----------:|:----------:|:----------:|
| PostgreSQL | Simple query (point lookup by PK) | 2 ms | 5 ms | 10 ms |
| PostgreSQL | Filtered list with pagination | 5 ms | 15 ms | 30 ms |
| PostgreSQL | Complex query (multi-table join, JSONB) | 10 ms | 30 ms | **50 ms** |
| PostgreSQL | Write (single row INSERT/UPDATE) | 3 ms | 8 ms | 15 ms |
| PostgreSQL | Transaction (multi-row write) | 5 ms | 15 ms | 30 ms |
| DynamoDB | GetItem (single item read) | 2 ms | 5 ms | **10 ms** |
| DynamoDB | Query (partition scan, up to 100 items) | 5 ms | 8 ms | 15 ms |
| DynamoDB | PutItem / UpdateItem (single write) | 3 ms | 6 ms | 10 ms |
| DynamoDB | BatchWriteItem (up to 25 items) | 10 ms | 20 ms | 30 ms |
| Redis | GET / SET (single key) | 0.1 ms | 0.3 ms | 1 ms |
| Redis | HGETALL (small hash, <20 fields) | 0.2 ms | 0.5 ms | 1 ms |
| Redis | Sorted Set ops (ZADD, ZCARD, ZRANGEBYSCORE) | 0.2 ms | 0.5 ms | **2 ms** |
| Redis | Pipeline (3-5 commands) | 0.3 ms | 0.8 ms | 2 ms |
| Redis | Lua script (rate-limit check) | 0.3 ms | 0.8 ms | **5 ms** |

### 7.2 Throughput Targets

| Store | Metric | 100 Users | 500 Users | 1000 Users |
|-------|--------|:---------:|:---------:|:----------:|
| PostgreSQL | Queries/second (peak) | 200 | 800 | 1,500 |
| PostgreSQL | Writes/second (peak) | 50 | 200 | 400 |
| DynamoDB | Read requests/second (peak) | 500 | 2,000 | 5,000 |
| DynamoDB | Write requests/second (peak) | 200 | 800 | 2,000 |
| Redis | Commands/second (peak) | 5,000 | 20,000 | 50,000 |

### 7.3 Monitoring and Alerting

Performance targets are monitored via CloudWatch custom metrics:

```python
# Emitted by the data access layer on every query
cloudwatch.put_metric_data(
    Namespace="A2TW/DataLayer",
    MetricData=[{
        "MetricName": "QueryLatency",
        "Value": latency_ms,
        "Unit": "Milliseconds",
        "Dimensions": [
            {"Name": "Store", "Value": "postgresql"},
            {"Name": "Service", "Value": "agent-management"},
            {"Name": "Operation", "Value": "list_agents"},
        ],
    }]
)
```

Alarms trigger when p99 latency exceeds 2x the target for 5 consecutive minutes.

---

## 8. Cost Projection

### 8.1 Aurora PostgreSQL Serverless v2

| Component | 100 Users | 500 Users | 1000 Users |
|-----------|:---------:|:---------:|:----------:|
| ACU-hours (avg 1 ACU / 2 ACU / 4 ACU) | 730 | 1,460 | 2,920 |
| Compute ($0.12/ACU-hour) | $87.60 | $175.20 | $350.40 |
| Storage (10 GB / 30 GB / 60 GB @ $0.10/GB-month) | $1.00 | $3.00 | $6.00 |
| I/O ($0.20/million requests, est. 50M/100M/200M) | $10.00 | $20.00 | $40.00 |
| Backups (included up to cluster size) | $0 | $0 | $0 |
| **Subtotal** | **$98.60** | **$198.20** | **$396.40** |

### 8.2 DynamoDB (On-Demand)

| Component | 100 Users | 500 Users | 1000 Users |
|-----------|:---------:|:---------:|:----------:|
| Write Request Units (est. 15M / 60M / 150M per month) | $18.75 | $75.00 | $187.50 |
| Read Request Units (est. 30M / 120M / 300M per month) | $7.50 | $30.00 | $75.00 |
| Storage (5 GB / 20 GB / 50 GB @ $0.25/GB-month) | $1.25 | $5.00 | $12.50 |
| DynamoDB Streams (for audit + cost events) | $2.00 | $8.00 | $15.00 |
| **Subtotal** | **$29.50** | **$118.00** | **$290.00** |

### 8.3 ElastiCache Redis

| Component | 100 Users | 500 Users | 1000 Users |
|-----------|:---------:|:---------:|:----------:|
| Instance type | r7g.medium | r7g.large | r7g.xlarge |
| On-demand price (single node) | $0.158/hr | $0.316/hr | $0.632/hr |
| Monthly (730 hrs) | $115.34 | $230.68 | $461.36 |
| Data transfer (intra-VPC, minimal) | ~$2 | ~$5 | ~$10 |
| **Subtotal** | **$117.34** | **$235.68** | **$471.36** |

Note: Reserved instance pricing (1-year) reduces Redis cost by ~35%.

### 8.4 Total Monthly Data Layer Cost

| Store | 100 Users | 500 Users | 1000 Users |
|-------|:---------:|:---------:|:----------:|
| Aurora PostgreSQL | $98.60 | $198.20 | $396.40 |
| DynamoDB | $29.50 | $118.00 | $290.00 |
| ElastiCache Redis | $117.34 | $235.68 | $471.36 |
| **Total** | **$245.44** | **$551.88** | **$1,157.76** |

### 8.5 Cost Per User Per Month

| Scale | Total Data Layer | Per User |
|-------|:----------------:|:--------:|
| 100 users | $245 | $2.45 |
| 500 users | $552 | $1.10 |
| 1000 users | $1,158 | $1.16 |

Cost per user improves at scale due to Aurora's base cost amortization. DynamoDB scales linearly with usage. Redis scales in instance-size steps.

### 8.6 Cost Optimization Opportunities

| Optimization | Savings Estimate | When to Apply |
|-------------|:----------------:|---------------|
| Aurora Reserved Instance (1-year) | ~30% on compute | After 3 months of stable usage data |
| Redis Reserved Instance (1-year) | ~35% on node | After confirming instance size |
| DynamoDB Reserved Capacity | ~25% on RRU/WRU | After 6 months of stable traffic patterns |
| Aurora ACU minimum = 0.5 (not higher) | Saves during off-hours | From launch (default setting) |
| DynamoDB TTL on ephemeral tables | Reduces storage cost | From launch (built into table design) |
| Redis key eviction for non-critical caches | Avoids over-sizing instance | From launch (configured via eviction policy) |

---

## 9. Summary Decision Table

| Data Category | Primary Store | Rationale |
|---------------|:------------:|-----------|
| User accounts, roles, quotas | Aurora PostgreSQL | ACID, referential integrity, complex queries |
| Agent definitions, harness configs | Aurora PostgreSQL | Relational + JSONB for flexible configs |
| Skill registry, versions, approvals | Aurora PostgreSQL | Version history, approval workflow queries |
| MOB orchestration configs | Aurora PostgreSQL | Relational topology, joins with agents |
| Workspace definitions, sub-configs | Aurora PostgreSQL | Complex nested configuration |
| Guardrail rules, templates | Aurora PostgreSQL | JSONB rules with structured metadata |
| System proposals, generation sessions | Aurora PostgreSQL | Relational + S3 for large payloads |
| IAM policies, compliance scores | Aurora PostgreSQL | Complex governance queries |
| Credential metadata | DynamoDB | User-partitioned key lookups |
| Deployment records, version history | DynamoDB | Write-heavy state machine transitions |
| Notifications | DynamoDB | User-partitioned feed, TTL cleanup |
| Audit events (hot copy) | DynamoDB | Append-only, high-throughput ingestion |
| Workspace memory state | DynamoDB | Key-value with versioning |
| Monitoring metrics (aggregated) | DynamoDB | Time-series key lookups |
| Cost metering counters | DynamoDB | Atomic increment counters |
| Cost aggregates | DynamoDB | Pre-computed rollups |
| Budget definitions | DynamoDB | Simple key lookups |
| Audit configuration | DynamoDB | Simple key lookups with Redis cache |
| Copilot sessions | DynamoDB | Ephemeral conversation state, TTL |
| Permission cache | Redis | Sub-ms reads on every request |
| Rate-limit windows | Redis | Sorted set sliding window |
| Token budget counters (real-time) | Redis | Atomic INCRBY with threshold checks |
| Session data | Redis | 24h TTL, fast reads |
| Dashboard snapshots | Redis | Short TTL, fast reads |
| Guardrail config cache | Redis | Avoid repeated PostgreSQL reads |
| Audit level cache | Redis | Fast lookup in ingestion pipeline |
| Circuit breaker state | Redis | Cross-instance state sharing |
