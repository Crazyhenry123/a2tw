# DynamoDB Table Design

## Table of Contents

1. [credential-metadata](#1-credential-metadata)
2. [deployments](#2-deployments)
3. [deployment-versions](#3-deployment-versions)
4. [notifications](#4-notifications)
5. [admin-messages](#5-admin-messages)
6. [audit-events](#6-audit-events)
7. [workspace-memory](#7-workspace-memory)
8. [monitoring-metrics](#8-monitoring-metrics)
9. [cost-counters](#9-cost-counters)
10. [cost-aggregates](#10-cost-aggregates)
11. [copilot-sessions](#11-copilot-sessions)
12. [audit-config](#12-audit-config)
13. [budgets](#13-budgets)
14. [pricing-entries](#14-pricing-entries)
15. [notification-preferences](#15-notification-preferences)
16. [DynamoDB Best Practices Applied](#16-dynamodb-best-practices-applied)

---

## 1. credential-metadata

**Service owner**: Credential & Resource Service

**Purpose**: Stores metadata about user credentials (AWS account connections, API keys) without storing the actual secrets (those live in AWS Secrets Manager). Enables listing, searching, and managing credentials per user.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `user_id` | String | `"user-550e8400-..."` | All credential operations are scoped to a user. Distributes evenly across active users. |
| **Sort Key** | `credential_id` | String | `"cred-7c9e6679-..."` | UUID, enables fetching a specific credential or scanning all credentials for a user. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | List user's credentials | Query | `PK = user_id` | Optional: `status = "active"` | Medium (page load) |
| 2 | Get specific credential | Query | `PK = user_id, SK = credential_id` | None | Medium |
| 3 | Create credential | PutItem | `PK = user_id, SK = credential_id` | None | Low |
| 4 | Update credential status | UpdateItem | `PK = user_id, SK = credential_id` | Condition: `status != "deleted"` | Low |
| 5 | Delete (soft) credential | UpdateItem | `PK = user_id, SK = credential_id` | SET `status = "deleted"` | Low |
| 6 | List all credentials (admin) | GSI query | GSI: `status-index` | `PK = status` | Rare (admin view) |
| 7 | Find by provider type | GSI query | GSI: `provider-index` | `PK = provider_type` | Rare (admin analytics) |

### Global Secondary Indexes

| GSI Name | Partition Key | Sort Key | Projected | Purpose |
|----------|:-------------|:---------|-----------|---------|
| `status-index` | `status` | `updated_at` | ALL | Admin: list all active/expired/revoked credentials |
| `provider-index` | `provider_type` | `created_at` | KEYS_ONLY | Admin: count credentials by provider (AWS, GitHub, etc.) |

### Item Schema

```json
{
  "user_id": "user-550e8400-e29b-41d4-a716-446655440001",
  "credential_id": "cred-7c9e6679-4321-4fb8-b44f-012345678901",
  "name": "Production AWS Account",
  "provider_type": "aws",
  "account_identifier": "123456789012",
  "status": "active",
  "masked_key": "AKIA****WXYZ",
  "secrets_manager_arn": "arn:aws:secretsmanager:us-east-1:...:secret:a2tw/cred-7c9e...",
  "last_validated_at": "2026-04-11T08:00:00Z",
  "validation_status": "valid",
  "discovered_resources": {
    "ec2_instances": 12,
    "s3_buckets": 5,
    "lambda_functions": 23,
    "last_scan_at": "2026-04-10T22:00:00Z"
  },
  "created_at": "2026-03-01T10:00:00Z",
  "updated_at": "2026-04-11T08:00:00Z"
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~500 bytes |
| Capacity mode | On-demand |
| TTL field | None (credentials managed explicitly) |
| Estimated items (1000 users, avg 3 creds each) | ~3,000 |

---

## 2. deployments

**Service owner**: Deployment & Runtime Service

**Purpose**: Tracks the current state and metadata of every deployment. Each deployment represents a deployed AI system (workspace output).

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `deployment_id` | String | `"deploy-01HXYZ..."` | ULID -- each deployment is globally unique. Direct lookup by ID is the primary pattern. |
| **Sort Key** | None | | | Single-item table per deployment (no need for range queries on this table; versions are in deployment-versions). |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Get deployment by ID | GetItem | `PK = deployment_id` | None | High |
| 2 | Create deployment | PutItem | `PK = deployment_id` | None | Medium |
| 3 | Update deployment status | UpdateItem | `PK = deployment_id` | Condition: `current_status IN (:valid_transitions)` | Medium |
| 4 | List deployments by user | GSI query | GSI: `user-index` | Optional: `status` filter | Medium |
| 5 | List deployments by workspace | GSI query | GSI: `workspace-index` | Optional: `status` filter | Medium |
| 6 | List active deployments (admin) | GSI query | GSI: `status-index` | `PK = "running"` | Low |
| 7 | Find deployment by workspace + latest | GSI query | GSI: `workspace-index` | `ScanIndexForward = false, Limit = 1` | Medium |

### Global Secondary Indexes

| GSI Name | Partition Key | Sort Key | Projected | Purpose |
|----------|:-------------|:---------|-----------|---------|
| `user-index` | `user_id` | `created_at` | ALL | List user's deployments sorted by creation |
| `workspace-index` | `workspace_id` | `created_at` | ALL | List workspace deployments, find latest |
| `status-index` | `status` | `updated_at` | KEYS_ONLY + `user_id`, `workspace_id` | Admin: list all deployments by status |

### Item Schema

```json
{
  "deployment_id": "deploy-01HXYZ1234567890ABCDEF",
  "workspace_id": "ws-550e8400-e29b-41d4-a716-446655440001",
  "user_id": "user-550e8400-e29b-41d4-a716-446655440002",
  "proposal_id": "prop-8a3b1c2d-4e5f-6789-0abc-def123456789",
  "status": "running",
  "current_version": 3,
  "endpoint_url": "https://gw-abc123.agentcore.us-east-1.amazonaws.com",
  "agentcore_config": {
    "gateway_id": "gw-abc123",
    "runtime_id": "rt-def456",
    "policy_ids": ["pol-001", "pol-002", "pol-003"],
    "workload_identity_ids": ["wid-agent-001", "wid-agent-002"]
  },
  "deployed_agents": ["agent-001", "agent-002", "agent-003"],
  "deployed_mobs": ["mob-001"],
  "error_message": null,
  "created_at": "2026-04-10T14:30:00Z",
  "updated_at": "2026-04-11T09:35:00Z",
  "started_at": "2026-04-10T14:35:00Z",
  "stopped_at": null
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~1 KB |
| Capacity mode | On-demand |
| TTL field | None (deployments persist for history) |
| Estimated items (1000 users, avg 5 deployments each) | ~5,000 |

---

## 3. deployment-versions

**Service owner**: Deployment & Runtime Service

**Purpose**: Immutable version history for each deployment. Every configuration change or redeployment creates a new version.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `deployment_id` | String | `"deploy-01HXYZ..."` | Groups all versions of a deployment. |
| **Sort Key** | `version` | Number | `3` | Monotonically increasing version number. Enables range queries for version history. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Get specific version | Query | `PK = deployment_id, SK = version` | None | Medium |
| 2 | List all versions (latest first) | Query | `PK = deployment_id, ScanIndexForward = false` | None | Medium |
| 3 | Get latest version | Query | `PK = deployment_id, ScanIndexForward = false, Limit = 1` | None | High |
| 4 | Create new version | PutItem | `PK = deployment_id, SK = version` | Condition: `attribute_not_exists(SK)` | Medium |
| 5 | List versions in date range | Query | `PK = deployment_id, SK BETWEEN :v1 AND :v2` | None | Low |

### Global Secondary Indexes

None required -- all access patterns are satisfied by the primary key.

### Item Schema

```json
{
  "deployment_id": "deploy-01HXYZ1234567890ABCDEF",
  "version": 3,
  "status": "deployed",
  "change_type": "config_update",
  "change_description": "Updated agent-001 harness timeout from 30s to 60s",
  "deployed_by": "user-550e8400-e29b-41d4-a716-446655440002",
  "system_spec_s3_key": "s3://a2tw-system-specs-prod/deploy-01HXYZ.../v3/spec.json",
  "artifact_s3_key": "s3://a2tw-deployment-artifacts-prod/deploy-01HXYZ.../v3/bundle.zip",
  "agent_configs": {
    "agent-001": { "model_id": "claude-sonnet-4-6-v1", "harness": { "timeout_ms": 60000 } },
    "agent-002": { "model_id": "claude-haiku-3", "harness": { "timeout_ms": 30000 } }
  },
  "cedar_policies_snapshot": ["pol-001-v2", "pol-002-v1"],
  "rollback_from_version": null,
  "created_at": "2026-04-11T09:35:00Z"
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~2 KB (includes embedded config snapshots) |
| Capacity mode | On-demand |
| TTL field | None (version history is permanent) |
| Estimated items (5,000 deployments, avg 5 versions each) | ~25,000 |

---

## 4. notifications

**Service owner**: Notification Service

**Purpose**: User notification feed. Each user has their own partition of notifications, sorted chronologically for efficient "latest first" retrieval.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `user_id` | String | `"user-550e8400-..."` | Partitions by user -- each user only reads their own notifications. |
| **Sort Key** | `notification_id` | String | `"notif-01HXYZ..."` | ULID -- sorts chronologically. Enables latest-first queries. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Get latest notifications | Query | `PK = user_id, ScanIndexForward = false, Limit = 20` | None | High (page load) |
| 2 | Get unread notifications | Query | `PK = user_id, ScanIndexForward = false` | Filter: `read_at IS NULL` | High |
| 3 | Mark notification read | UpdateItem | `PK = user_id, SK = notification_id` | SET `read_at = :now` | Medium |
| 4 | Mark all read | BatchWrite or Query + BatchUpdate | `PK = user_id` | Filter: `read_at IS NULL` | Low |
| 5 | Get unread count | Query (Count) | `PK = user_id` | Filter: `read_at IS NULL` | High (badge count) |
| 6 | Create notification | PutItem | `PK = user_id, SK = notification_id` | None | Medium |
| 7 | Delete notification | DeleteItem | `PK = user_id, SK = notification_id` | None | Low |

### Global Secondary Indexes

| GSI Name | Partition Key | Sort Key | Projected | Purpose |
|----------|:-------------|:---------|-----------|---------|
| `type-index` | `user_id` | `notification_type` | KEYS_ONLY | Filter notifications by type (alert, info, action_required) |

### Item Schema

```json
{
  "user_id": "user-550e8400-e29b-41d4-a716-446655440001",
  "notification_id": "notif-01HXYZ1234567890ABCDEF",
  "notification_type": "deployment_succeeded",
  "severity": "info",
  "title": "Deployment Succeeded",
  "body": "Your AI system 'Quarterly Reporting' is now running.",
  "action_url": "/workspaces/ws-001/deployments/deploy-001",
  "source_service": "deployment-runtime",
  "source_event_id": "evt-abc123",
  "metadata": {
    "workspace_id": "ws-001",
    "deployment_id": "deploy-001"
  },
  "read_at": null,
  "created_at": "2026-04-11T09:35:00Z",
  "expires_at": 1752278400
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~400 bytes |
| Capacity mode | On-demand |
| TTL field | `expires_at` (epoch seconds, 90 days from creation) |
| Estimated items (1000 users, avg 200 active notifications each) | ~200,000 |

---

## 5. admin-messages

**Service owner**: Notification Service

**Purpose**: Private messages from admin to specific users (e.g., compliance reminders, account actions). Separate from notifications because they have different access patterns and lifecycle.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `message_id` | String | `"amsg-01HXYZ..."` | ULID -- globally unique. Messages are looked up by ID from notification links. |
| **Sort Key** | None | | | Single-item lookups. Listing is done via GSI. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Get message by ID | GetItem | `PK = message_id` | None | Medium |
| 2 | Create message | PutItem | `PK = message_id` | None | Low |
| 3 | List messages for user | GSI query | GSI: `recipient-index` | `PK = recipient_user_id` | Low |
| 4 | List messages by admin sender | GSI query | GSI: `sender-index` | `PK = sender_admin_id` | Rare |
| 5 | Mark message acknowledged | UpdateItem | `PK = message_id` | SET `acknowledged_at = :now` | Low |

### Global Secondary Indexes

| GSI Name | Partition Key | Sort Key | Projected | Purpose |
|----------|:-------------|:---------|-----------|---------|
| `recipient-index` | `recipient_user_id` | `created_at` | ALL | List messages received by a user |
| `sender-index` | `sender_admin_id` | `created_at` | KEYS_ONLY | Admin: view messages they sent |

### Item Schema

```json
{
  "message_id": "amsg-01HXYZ1234567890ABCDEF",
  "sender_admin_id": "user-admin-001",
  "recipient_user_id": "user-550e8400-e29b-41d4-a716-446655440001",
  "subject": "Action Required: Credential Rotation",
  "body": "Your AWS credential 'Production Account' has not been rotated in 90 days. Please rotate it by April 20, 2026.",
  "priority": "high",
  "action_required": true,
  "action_url": "/credentials",
  "acknowledged_at": null,
  "created_at": "2026-04-11T10:00:00Z",
  "expires_at": 1750464000
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~600 bytes |
| Capacity mode | On-demand |
| TTL field | `expires_at` (epoch seconds, 180 days from creation) |
| Estimated items | ~5,000 (low volume, admin-initiated only) |

---

## 6. audit-events

**Service owner**: Centralized Audit Platform

**Purpose**: Hot copy of audit events for DynamoDB-based queries. The authoritative source of truth is S3 (Parquet, Object Lock). This table serves real-time queries from the Audit API when OpenSearch is not enabled.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `resource_key` | String | `"agent#agent-001"` | Format: `{resource_type}#{resource_id}`. Enables querying the audit trail for any specific resource. High cardinality ensures even partition distribution. |
| **Sort Key** | `timestamp` | String | `"2026-04-11T09:35:00.123Z"` | ISO 8601 with millisecond precision. Enables time-range queries per resource. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Resource audit trail | Query | `PK = resource_key, SK BETWEEN :start AND :end` | Optional: `action_category` filter | High |
| 2 | Latest events for resource | Query | `PK = resource_key, ScanIndexForward = false, Limit = 50` | None | High |
| 3 | Write audit event | PutItem | `PK = resource_key, SK = timestamp` | None | Very High (append-only) |
| 4 | User activity timeline | GSI query | GSI: `actor-index` | `PK = actor_id, SK BETWEEN :start AND :end` | Medium (admin investigation) |
| 5 | Events by category + time | GSI query | GSI: `category-index` | `PK = action_category, SK BETWEEN :start AND :end` | Low (admin search) |
| 6 | Events by trace ID | GSI query | GSI: `trace-index` | `PK = trace_id` | Low (correlation) |

### Global Secondary Indexes

| GSI Name | Partition Key | Sort Key | Projected | Purpose |
|----------|:-------------|:---------|-----------|---------|
| `actor-index` | `actor_id` | `timestamp` | ALL | User/agent activity timeline reconstruction |
| `category-index` | `action_category` | `timestamp` | KEYS_ONLY + `actor_id`, `resource_key` | Filter events by category (auth_event, config_change, etc.) |
| `trace-index` | `trace_id` | `timestamp` | KEYS_ONLY + `actor_id`, `resource_key`, `action_category` | Correlate all events in a distributed trace |

### Item Schema

```json
{
  "resource_key": "agent#agent-550e8400-e29b-41d4-a716-446655440001",
  "timestamp": "2026-04-11T09:35:00.123Z",
  "audit_id": "aud-7c9e6679-4321-4fb8-b44f-012345678901",
  "actor_id": "user-550e8400-e29b-41d4-a716-446655440002",
  "actor_type": "user",
  "actor_name": "Jane Smith",
  "action_category": "config_change",
  "action_operation": "agent.update.harness",
  "action_status": "success",
  "resource_type": "agent",
  "resource_id": "agent-550e8400-e29b-41d4-a716-446655440001",
  "detail": {
    "before": { "timeout": { "step_timeout_ms": 30000 } },
    "after": { "timeout": { "step_timeout_ms": 60000 } }
  },
  "trace_id": "1-abc-def-123",
  "source_service": "agent-management",
  "risk_level": "low",
  "integrity_hash": "sha256:a1b2c3d4e5f6...",
  "expires_at": 1760054400
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~1 KB (varies by event type; config changes with before/after diffs are larger) |
| Capacity mode | On-demand |
| TTL field | `expires_at` (epoch seconds, 90 days -- S3 is the permanent store) |
| Estimated items (1000 users, ~3M events/day, 90-day retention) | ~270M items |

**Note**: At scale, the `category-index` GSI on `action_category` can develop hot partitions since `api_call` and `tool_invocation` dominate event volume. Mitigation: prefix the category key with a shard number (`"api_call#3"`) and scatter-gather on read. See section 16.1 for details.

---

## 7. workspace-memory

**Service owner**: Workspace Service

**Purpose**: Stores global memory state for workspaces. Memory is a key-value store with versioning, enabling rollback and history viewing.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `workspace_key` | String | `"ws-001#user_preferences"` | Format: `{workspace_id}#{memory_key}`. Partitions by workspace + specific memory entry. |
| **Sort Key** | `version` | Number | `5` | Monotonically increasing. Enables fetching current (latest) or historical versions. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Get latest value for a key | Query | `PK = workspace_key, ScanIndexForward = false, Limit = 1` | None | High (agent runtime reads) |
| 2 | Get specific version | Query | `PK = workspace_key, SK = version` | None | Low |
| 3 | List version history | Query | `PK = workspace_key, ScanIndexForward = false` | None | Low |
| 4 | Write new version | PutItem | `PK = workspace_key, SK = version` | Condition: `attribute_not_exists(SK)` | Medium |
| 5 | List all keys for workspace | GSI query | GSI: `workspace-keys-index` | `PK = workspace_id` | Low (admin/debug) |

### Global Secondary Indexes

| GSI Name | Partition Key | Sort Key | Projected | Purpose |
|----------|:-------------|:---------|-----------|---------|
| `workspace-keys-index` | `workspace_id` | `memory_key` | KEYS_ONLY + `version`, `updated_at` | List all memory keys for a workspace |

### Item Schema

```json
{
  "workspace_key": "ws-550e8400-e29b-41d4-a716-446655440001#user_preferences",
  "version": 5,
  "workspace_id": "ws-550e8400-e29b-41d4-a716-446655440001",
  "memory_key": "user_preferences",
  "value": {
    "preferred_chart_type": "bar",
    "default_time_range": "7d",
    "notification_frequency": "daily"
  },
  "written_by": "agent-001",
  "written_by_type": "agent",
  "previous_version": 4,
  "created_at": "2026-04-11T09:40:00Z",
  "updated_at": "2026-04-11T09:40:00Z"
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~500 bytes (value depends on memory content) |
| Capacity mode | On-demand |
| TTL field | None (memory persists while workspace exists; old versions can be pruned by application logic) |
| Estimated items (1000 users, avg 3 workspaces, avg 10 keys, avg 5 versions) | ~150,000 |

---

## 8. monitoring-metrics

**Service owner**: Monitoring & Alerting Service

**Purpose**: Aggregated dashboard metrics for deployed AI systems. Pre-computed from CloudWatch metrics for fast dashboard rendering. CloudWatch is the source of truth; this table is a materialized view for the platform UI.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `metric_key` | String | `"deploy-001#success_rate"` | Format: `{system_id}#{metric_name}`. Each deployed system has multiple metrics. |
| **Sort Key** | `timestamp` | String | `"2026-04-11T09:00:00Z"` | Hourly or minute-level granularity depending on metric type. Enables time-range queries. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Get metric time series | Query | `PK = metric_key, SK BETWEEN :start AND :end` | None | High (dashboard rendering) |
| 2 | Get latest metric value | Query | `PK = metric_key, ScanIndexForward = false, Limit = 1` | None | High (dashboard summary cards) |
| 3 | Write aggregated metric | PutItem | `PK = metric_key, SK = timestamp` | None | High (from monitoring pipeline) |
| 4 | List all metrics for a system | GSI query | GSI: `system-index` | `PK = system_id` | Medium |

### Global Secondary Indexes

| GSI Name | Partition Key | Sort Key | Projected | Purpose |
|----------|:-------------|:---------|-----------|---------|
| `system-index` | `system_id` | `metric_name` | KEYS_ONLY | Discover all metric types for a deployed system |

### Item Schema

```json
{
  "metric_key": "deploy-01HXYZ#success_rate",
  "timestamp": "2026-04-11T09:00:00Z",
  "system_id": "deploy-01HXYZ",
  "metric_name": "success_rate",
  "granularity": "hourly",
  "value": 98.5,
  "unit": "percent",
  "dimensions": {
    "agent_id": null,
    "tool_name": null
  },
  "sample_count": 1200,
  "min_value": 95.0,
  "max_value": 100.0,
  "created_at": "2026-04-11T10:00:00Z",
  "expires_at": 1749686400
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~300 bytes |
| Capacity mode | On-demand |
| TTL field | `expires_at` (epoch seconds, 30 days -- CloudWatch is the long-term store) |
| Estimated items (100 deployments, 10 metrics each, hourly for 30 days) | ~720,000 |

---

## 9. cost-counters

**Service owner**: Cost Intelligence & Metering Service

**Purpose**: Real-time cost aggregation counters updated atomically by the metering pipeline Lambda. Enables immediate cost visibility without waiting for hourly rollup.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `scope_period` | String | `"user#user-001#2026-04"` | Format: `{scope}#{scope_id}#{period}`. Scope is user/dept/org/model/system. Period is YYYY-MM or YYYY-MM-DD. High cardinality across users and time periods. |
| **Sort Key** | `dimension` | String | `"total"` | Breakdown dimension: "total", "model#claude-sonnet", "agent#agent-001", etc. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Get user's monthly total | GetItem | `PK = "user#user-001#2026-04", SK = "total"` | None | High (dashboard) |
| 2 | Get user's monthly breakdown | Query | `PK = "user#user-001#2026-04"` | None | Medium (drill-down) |
| 3 | Atomic increment on metering event | UpdateItem | `PK = scope_period, SK = dimension` | `ADD tokens_in :n, tokens_out :m, cost_cents :c, invocations :i` | Very High |
| 4 | Get daily total for user | GetItem | `PK = "user#user-001#2026-04-11", SK = "total"` | None | Medium |
| 5 | Get org monthly total | GetItem | `PK = "org#acme#2026-04", SK = "total"` | None | Medium |
| 6 | Get department breakdown | Query | `PK = "dept#data-engineering#2026-04"` | None | Medium |
| 7 | Get model usage across org | GetItem | `PK = "model#claude-sonnet#2026-04", SK = "total"` | None | Low |

### Global Secondary Indexes

None required. All access patterns use the composite primary key directly. The key design enables all required query patterns:
- Scope + period + dimension = exact counter
- Scope + period (no SK) = full breakdown for that scope/period

### Item Schema

```json
{
  "scope_period": "user#user-550e8400#2026-04",
  "dimension": "total",
  "tokens_in": 1800000,
  "tokens_out": 720000,
  "cost_cents": 12745,
  "invocations": 45000,
  "last_updated": "2026-04-11T10:30:00.123Z"
}
```

Additional example entries for the same user:

```json
{ "scope_period": "user#user-550e8400#2026-04", "dimension": "model#claude-sonnet", "tokens_in": 1200000, "tokens_out": 500000, "cost_cents": 8920, "invocations": 30000, "last_updated": "2026-04-11T10:30:00.123Z" }
{ "scope_period": "user#user-550e8400#2026-04", "dimension": "agent#agent-001", "tokens_in": 900000, "tokens_out": 360000, "cost_cents": 5230, "invocations": 22000, "last_updated": "2026-04-11T10:29:55.456Z" }
{ "scope_period": "user#user-550e8400#2026-04-11", "dimension": "total", "tokens_in": 85000, "tokens_out": 34000, "cost_cents": 580, "invocations": 2100, "last_updated": "2026-04-11T10:30:00.123Z" }
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~150 bytes |
| Capacity mode | On-demand |
| TTL field | None (counters are retained for historical reference; storage is trivial) |
| Estimated items (1000 users x 12 months x avg 15 dimensions) | ~180,000 per year |

---

## 10. cost-aggregates

**Service owner**: Cost Intelligence & Metering Service

**Purpose**: Pre-computed aggregates written by the hourly aggregation Lambda. Includes full breakdown JSON and optional forecast data. Serves the dashboard and admin analytics APIs directly.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `scope` | String | `"user#user-001"` | Format: `{scope_type}#{scope_id}`. Scope is the entity being aggregated. |
| **Sort Key** | `period` | String | `"monthly#2026-04"` | Format: `{period_type}#{period_value}`. Enables querying daily/monthly/quarterly aggregates. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Get user's monthly aggregate | GetItem | `PK = "user#user-001", SK = "monthly#2026-04"` | None | High (dashboard) |
| 2 | Get user's daily history | Query | `PK = "user#user-001", SK BEGINS_WITH "daily#2026-04"` | None | Medium (trend chart) |
| 3 | Get department monthly aggregate | GetItem | `PK = "dept#data-eng", SK = "monthly#2026-04"` | None | Medium |
| 4 | Write aggregate (hourly job) | PutItem | `PK = scope, SK = period` | None | Medium (hourly batch) |
| 5 | Get forecast for scope | GetItem | `PK = "user#user-001", SK = "monthly#2026-04"` | Extract `forecast` attribute | Medium |
| 6 | Get historical monthly trend | Query | `PK = "user#user-001", SK BEGINS_WITH "monthly#"` | None | Low |

### Global Secondary Indexes

None required. The composite key design covers all access patterns.

### Item Schema

```json
{
  "scope": "user#user-550e8400",
  "period": "monthly#2026-04",
  "breakdown": {
    "total": {
      "tokens_in": 1800000,
      "tokens_out": 720000,
      "cost_usd": 127.45,
      "invocations": 45000
    },
    "by_model": {
      "claude-sonnet": { "tokens_in": 1200000, "tokens_out": 500000, "cost_usd": 89.20, "invocations": 30000 },
      "claude-haiku": { "tokens_in": 600000, "tokens_out": 220000, "cost_usd": 21.40, "invocations": 15000 }
    },
    "by_agent": {
      "agent-001": { "cost_usd": 52.30, "invocations": 22000 },
      "agent-002": { "cost_usd": 38.10, "invocations": 15000 }
    },
    "by_workspace": {
      "ws-001": { "cost_usd": 98.40, "invocations": 38000 }
    },
    "by_category": {
      "ai_model": { "cost_usd": 105.60 },
      "platform": { "cost_usd": 18.20 },
      "storage": { "cost_usd": 3.65 }
    }
  },
  "forecast": {
    "projected_month_end_usd": 198.00,
    "trend": "increasing",
    "percent_change_vs_last_month": 12.3,
    "confidence_interval": [183.00, 213.00]
  },
  "computed_at": "2026-04-11T10:00:00Z"
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~2 KB (varies by number of agents/models/workspaces) |
| Capacity mode | On-demand |
| TTL field | None (aggregates persist for historical trend analysis) |
| Estimated items (1000 users x 12 months x 30 daily + 12 monthly) | ~504,000 per year |

---

## 11. copilot-sessions

**Service owner**: Platform Copilot Service

**Purpose**: Stores ephemeral conversation sessions between users and the Platform Copilot. Sessions include message history, tool call records, and context references.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `user_id` | String | `"user-550e8400-..."` | Partitions by user. Users only access their own sessions. |
| **Sort Key** | `session_id` | String | `"cs-01HXYZ..."` | ULID -- sorts chronologically. Enables listing latest sessions. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Get active/latest session | Query | `PK = user_id, ScanIndexForward = false, Limit = 1` | Filter: `status = "active"` | High |
| 2 | Get session by ID | Query | `PK = user_id, SK = session_id` | None | High |
| 3 | List recent sessions | Query | `PK = user_id, ScanIndexForward = false, Limit = 10` | None | Medium |
| 4 | Create session | PutItem | `PK = user_id, SK = session_id` | None | Medium |
| 5 | Update session (append message) | UpdateItem | `PK = user_id, SK = session_id` | `SET messages = list_append(messages, :new_msg)` | High |
| 6 | Close session | UpdateItem | `PK = user_id, SK = session_id` | SET `status = "closed", closed_at = :now` | Low |

### Global Secondary Indexes

| GSI Name | Partition Key | Sort Key | Projected | Purpose |
|----------|:-------------|:---------|-----------|---------|
| `workspace-sessions-index` | `workspace_id` | `created_at` | KEYS_ONLY + `user_id` | Find Copilot sessions related to a workspace (admin investigation) |

### Item Schema

```json
{
  "user_id": "user-550e8400-e29b-41d4-a716-446655440001",
  "session_id": "cs-01HXYZ1234567890ABCDEF",
  "workspace_id": "ws-550e8400-e29b-41d4-a716-446655440001",
  "status": "active",
  "model_tier": "sonnet",
  "messages": [
    {
      "role": "user",
      "content": "Help me set up a team for data monitoring",
      "timestamp": "2026-04-11T09:06:00Z"
    },
    {
      "role": "assistant",
      "content": "I can help you create a MOB for data monitoring...",
      "timestamp": "2026-04-11T09:06:02Z",
      "tool_calls": [
        {
          "tool": "list_agents",
          "params": { "workspace_id": "ws-001" },
          "result_summary": "Found 3 agents"
        }
      ]
    },
    {
      "role": "assistant",
      "content": "I suggest creating a MOB with DataBot and CodeAssist...",
      "timestamp": "2026-04-11T09:06:05Z",
      "proposed_action": {
        "tool": "create_mob",
        "params": { "name": "Data Monitoring Team", "members": ["agent-001", "agent-002"] },
        "requires_confirmation": true
      }
    },
    {
      "role": "user",
      "content": "Yes, create it",
      "timestamp": "2026-04-11T09:06:10Z"
    },
    {
      "role": "assistant",
      "content": "Done! MOB 'Data Monitoring Team' has been created.",
      "timestamp": "2026-04-11T09:06:12Z",
      "executed_action": {
        "tool": "create_mob",
        "result": { "mob_id": "mob-003" }
      }
    }
  ],
  "context_refs": ["ws-001", "agent-001", "agent-002"],
  "total_tokens_in": 4500,
  "total_tokens_out": 2800,
  "total_cost_cents": 42,
  "created_at": "2026-04-11T09:06:00Z",
  "updated_at": "2026-04-11T09:10:00Z",
  "closed_at": null,
  "expires_at": 1749600000
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~5 KB (grows with conversation length; long sessions may reach 50 KB) |
| Capacity mode | On-demand |
| TTL field | `expires_at` (epoch seconds, 7 days after last activity) |
| Estimated items (1000 users, avg 2 active + 10 recent sessions) | ~12,000 |

**Note**: DynamoDB has a 400 KB item size limit. For very long Copilot sessions (>50 messages), the service should either (a) truncate older messages from the DynamoDB item while preserving a summary, or (b) store the full message history in S3 and keep only the latest N messages in DynamoDB.

---

## 12. audit-config

**Service owner**: Centralized Audit Platform

**Purpose**: Stores audit level configuration at global, department, and user scopes. The ingestion pipeline Lambda reads this (via Redis cache) to determine which events to process for each actor.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `scope_type` | String | `"department"` | One of: "global", "department", "user". Low cardinality but acceptable because item count is very small. |
| **Sort Key** | `scope_id` | String | `"Finance"` | The specific scope identifier. "global" for global scope, department name, or user ID. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Get global config | GetItem | `PK = "global", SK = "global"` | None | High (via Redis cache) |
| 2 | Get department config | GetItem | `PK = "department", SK = "Finance"` | None | Medium (via Redis cache) |
| 3 | Get user config | GetItem | `PK = "user", SK = user_id` | None | Medium (via Redis cache) |
| 4 | Resolve effective level for user | Application logic | GetItem user → GetItem dept → GetItem global | Most specific wins | High (via Redis cache) |
| 5 | List all department overrides | Query | `PK = "department"` | None | Rare (admin settings page) |
| 6 | List all user overrides | Query | `PK = "user"` | None | Rare (admin settings page) |
| 7 | Update config | PutItem | `PK = scope_type, SK = scope_id` | None | Rare (admin action) |

### Global Secondary Indexes

None required. The table is small (<1000 items) and all queries are point lookups or small partition scans.

### Item Schema

```json
{
  "scope_type": "department",
  "scope_id": "Finance",
  "audit_level": "full",
  "set_by": "user-admin-001",
  "set_by_name": "Admin User",
  "effective_from": "2026-04-01T00:00:00Z",
  "notes": "Regulatory audit preparation - full coverage required for Finance",
  "created_at": "2026-04-01T00:00:00Z",
  "updated_at": "2026-04-01T00:00:00Z"
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~300 bytes |
| Capacity mode | On-demand |
| TTL field | None (config is persistent) |
| Estimated items | ~100 (1 global + ~10 department overrides + ~90 user overrides) |

---

## 13. budgets

**Service owner**: Cost Intelligence & Metering Service

**Purpose**: Budget definitions at organization, department, and user levels. The metering pipeline checks budgets after incrementing counters to trigger threshold alerts.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `budget_id` | String | `"budget-01HXYZ..."` | ULID -- globally unique identifier for each budget. |
| **Sort Key** | None | | | Single-item lookups. Listing is done via GSI. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Get budget by ID | GetItem | `PK = budget_id` | None | Medium |
| 2 | Create budget | PutItem | `PK = budget_id` | None | Rare |
| 3 | Update budget | UpdateItem | `PK = budget_id` | None | Rare |
| 4 | Update current spend | UpdateItem | `PK = budget_id` | `ADD current_spend_cents :amount` | Very High (metering pipeline) |
| 5 | Get budget for scope | GSI query | GSI: `scope-index` | `PK = scope_key` | High (metering pipeline check) |
| 6 | List all budgets (admin) | GSI query | GSI: `status-index` | `PK = "active"` | Low |
| 7 | Get budgets by scope type | GSI query | GSI: `scope-type-index` | `PK = "department"` | Low |
| 8 | Delete budget | DeleteItem | `PK = budget_id` | None | Rare |

### Global Secondary Indexes

| GSI Name | Partition Key | Sort Key | Projected | Purpose |
|----------|:-------------|:---------|-----------|---------|
| `scope-index` | `scope_key` | `period_type` | ALL | Find budget for a specific scope (e.g., "user#user-001") -- the metering pipeline uses this |
| `status-index` | `status` | `scope_key` | ALL | List all active budgets |
| `scope-type-index` | `scope_type` | `scope_key` | KEYS_ONLY + `budget_amount_cents`, `current_spend_cents` | Admin: list all department budgets |

### Item Schema

```json
{
  "budget_id": "budget-01HXYZ1234567890ABCDEF",
  "scope_type": "department",
  "scope_id": "Data Engineering",
  "scope_key": "dept#Data Engineering",
  "period_type": "monthly",
  "budget_amount_cents": 800000,
  "current_spend_cents": 523000,
  "current_period": "2026-04",
  "alert_thresholds": [50, 80, 90, 100, 120],
  "last_alert_threshold_triggered": 50,
  "enforcement": "notify_only",
  "status": "active",
  "created_by": "user-admin-001",
  "created_at": "2026-03-15T10:00:00Z",
  "updated_at": "2026-04-11T10:30:00Z"
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~400 bytes |
| Capacity mode | On-demand |
| TTL field | None (budgets are managed explicitly) |
| Estimated items | ~200 (1 org + ~10 department + ~200 user budgets at 1000-user scale) |

---

## 14. pricing-entries

**Service owner**: Cost Intelligence & Metering Service

**Purpose**: Stores per-model pricing data used to compute cost from token usage. Each entry records the input/output price effective from a given date, enabling historical price tracking and future price scheduling.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `model_id` | String | `"claude-sonnet-4-6-v1"` | Each model has its own pricing history. Low total item count so partition distribution is not a concern. |
| **Sort Key** | `effective_from` | String | `"2026-04-01"` | ISO date. Enables querying the price effective at any point in time via range queries. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Get current price for model | Query | `PK = model_id, SK <= :today, ScanIndexForward = false, Limit = 1` | None | High (metering pipeline) |
| 2 | List all prices for model | Query | `PK = model_id` | None | Low (admin settings) |
| 3 | List all models | Scan | Full table scan | None | Rare (admin analytics, small table) |
| 4 | Create/update price entry | PutItem | `PK = model_id, SK = effective_from` | None | Rare (admin action) |
| 5 | Delete price entry | DeleteItem | `PK = model_id, SK = effective_from` | None | Rare |

### Global Secondary Indexes

None required. The table is small (< 200 items) and all queries are satisfied by the primary key or a full scan.

### Item Schema

```json
{
  "model_id": "claude-sonnet-4-6-v1",
  "effective_from": "2026-04-01",
  "input_price_per_1k_tokens": 0.003,
  "output_price_per_1k_tokens": 0.015,
  "provider": "anthropic",
  "capabilities": ["text", "vision", "tool_use"],
  "notes": "GA pricing effective April 2026"
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~200 bytes |
| Capacity mode | On-demand |
| TTL field | None (pricing history is retained permanently) |
| Estimated items (20 models, avg 5 price revisions each) | ~100 |

---

## 15. notification-preferences

**Service owner**: Notification Service

**Purpose**: Stores per-user notification channel preferences. Each user has a single item containing a JSON map of category-to-channel configuration, controlling how notifications are delivered (in-app, email, webhook) per category.

### Keys

| Key | Attribute | Type | Example | Rationale |
|-----|-----------|------|---------|-----------|
| **Partition Key** | `user_id` | String | `"user-550e8400-..."` | One preferences item per user. Direct lookup by user ID. |
| **Sort Key** | None | | | Single item per user — no need for a sort key. |

### Access Patterns

| # | Operation | Type | Key Condition | Filter | Frequency |
|---|-----------|------|---------------|--------|-----------|
| 1 | Get preferences for user | GetItem | `PK = user_id` | None | High (notification dispatch) |
| 2 | Update preferences | PutItem | `PK = user_id` | None | Low (settings page save) |
| 3 | Update single category | UpdateItem | `PK = user_id` | `SET preferences.#cat = :channels` | Low |
| 4 | Delete preferences (reset to defaults) | DeleteItem | `PK = user_id` | None | Rare |

### Global Secondary Indexes

None required. All access is by user ID point lookup.

### Item Schema

```json
{
  "user_id": "user-550e8400-e29b-41d4-a716-446655440001",
  "preferences": {
    "alert": { "in_app": true, "email": true, "webhook": false },
    "approval": { "in_app": true, "email": false, "webhook": true },
    "deployment_succeeded": { "in_app": true, "email": true, "webhook": false },
    "deployment_failed": { "in_app": true, "email": true, "webhook": true },
    "budget_threshold": { "in_app": true, "email": true, "webhook": false },
    "admin_message": { "in_app": true, "email": true, "webhook": false }
  },
  "updated_at": "2026-04-11T10:00:00Z"
}
```

### Capacity & Sizing

| Attribute | Value |
|-----------|-------|
| Item size estimate | ~400 bytes |
| Capacity mode | On-demand |
| TTL field | None (preferences persist while user exists) |
| Estimated items (1000 users) | ~1,000 |

---

## 16. DynamoDB Best Practices Applied

### 16.1 Avoiding Hot Partitions

**Problem**: DynamoDB distributes data across partitions based on the partition key hash. If many items share the same partition key, that partition becomes "hot" and throttles.

**How we avoid this:**

| Table | Partition Key Strategy | Distribution |
|-------|----------------------|-------------|
| credential-metadata | `user_id` (UUID) | Uniformly distributed across all active users |
| deployments | `deployment_id` (ULID) | Globally unique, high cardinality |
| deployment-versions | `deployment_id` (ULID) | Same deployment grouped (5-20 items max) -- acceptable |
| notifications | `user_id` (UUID) | Distributed across users; no single user dominates reads |
| audit-events | `resource_type#resource_id` | High cardinality -- thousands of distinct resources |
| cost-counters | `scope#scope_id#period` | High cardinality -- every user x every month is a unique key |
| cost-aggregates | `scope_type#scope_id` | Distributed across all users/departments |
| monitoring-metrics | `system_id#metric_name` | Distributed across deployed systems |

**Special consideration for audit-events GSI `category-index`**: The `action_category` partition key has only ~9 distinct values, and `api_call` and `tool_invocation` together account for ~65% of all events. To prevent this GSI from developing hot partitions at scale:

**Mitigation -- Write-time sharding:**

```python
SHARD_COUNT = 10  # for high-volume categories

def get_sharded_category(category: str) -> str:
    if category in ("api_call", "tool_invocation", "llm_call"):
        shard = random.randint(0, SHARD_COUNT - 1)
        return f"{category}#{shard}"
    return category  # low-volume categories don't need sharding

def query_by_category(category: str, start_time: str, end_time: str):
    if category in ("api_call", "tool_invocation", "llm_call"):
        # Scatter-gather across all shards
        futures = []
        for shard in range(SHARD_COUNT):
            futures.append(
                query_gsi("category-index", f"{category}#{shard}", start_time, end_time)
            )
        return merge_sorted(await asyncio.gather(*futures))
    else:
        return await query_gsi("category-index", category, start_time, end_time)
```

### 16.2 Single-Table Design Consideration

**Decision: Separate tables per domain, NOT single-table design.**

DynamoDB advocates often recommend single-table design (STD) where all entities share one table with overloaded keys. We deliberately chose separate tables because:

| Factor | Single-Table Design | Separate Tables (our choice) |
|--------|:------------------:|:---------------------------:|
| Service ownership clarity | Ambiguous -- multiple services share one table | Clear -- each service owns its tables |
| Access control (IAM) | Requires fine-grained IAM policies on key prefixes | Standard IAM per-table policies |
| Capacity management | All entities share throughput; noisy neighbor risk | Independent on-demand scaling per table |
| Schema evolution | One change affects all entities; coordination overhead | Independent evolution per service |
| Monitoring & alerting | Hard to attribute costs/throttles to specific entities | Per-table CloudWatch metrics |
| Backup & restore | All-or-nothing restore | Targeted per-table restore |
| Team autonomy | Multiple teams must coordinate on key design | Each team manages its own tables |

Single-table design is optimal when a single service manages all entities and needs to fetch multiple entity types in a single query (e.g., "get order + order items + customer in one Query"). Our architecture has clear service boundaries where cross-entity fetches happen at the application layer, not the database layer.

### 16.3 GSI Fan-Out Patterns

GSIs replicate writes to secondary indexes asynchronously. Design considerations:

**Write amplification budget**: Each GSI doubles the write cost for every item written to the base table. We limit GSI count per table:

| Table | GSI Count | Write Amplification |
|-------|:---------:|:-------------------:|
| credential-metadata | 2 | 3x |
| deployments | 3 | 4x |
| notifications | 1 | 2x |
| audit-events | 3 | 4x |
| copilot-sessions | 1 | 2x |
| budgets | 3 | 4x |
| All others | 0-1 | 1-2x |

**Projection strategy**: We use `KEYS_ONLY` projection on GSIs that serve filtering/discovery queries (where the application will fetch the full item from the base table if needed). We use `ALL` projection only on GSIs that serve high-frequency read paths where an extra GetItem round-trip is unacceptable.

**GSI lag awareness**: GSI updates are eventually consistent (typically <100ms but can be seconds under heavy load). Any code path that writes an item and immediately reads via GSI should either:
1. Use a consistent read on the base table instead, or
2. Accept eventual consistency (appropriate for listing/search use cases).

### 16.4 Composite Keys for Time-Range Queries

Several tables use composite sort keys that encode temporal ordering:

| Table | Sort Key | Time-Range Query |
|-------|----------|-----------------|
| audit-events | `timestamp` (ISO 8601) | `SK BETWEEN '2026-04-11T00:00:00Z' AND '2026-04-11T23:59:59Z'` |
| monitoring-metrics | `timestamp` (ISO 8601) | `SK BETWEEN :start AND :end` |
| cost-aggregates | `{period_type}#{period_value}` | `SK BEGINS_WITH 'daily#2026-04'` for all April daily data |
| deployment-versions | `version` (number) | `SK BETWEEN :v1 AND :v2` |
| workspace-memory | `version` (number) | `ScanIndexForward = false, Limit = 1` for latest |

**ISO 8601 string sort keys** sort lexicographically in chronological order, enabling efficient range queries without numeric conversions.

**ULID sort keys** (notifications, copilot-sessions) embed millisecond timestamps in the ID itself, sorting chronologically while remaining globally unique. This avoids the need for a separate timestamp sort key.

### 16.5 Conditional Writes for State Machines

Tables with status fields use conditional expressions to enforce valid state transitions:

```python
# Deployment status transition
dynamodb.update_item(
    TableName="deployments",
    Key={"deployment_id": deployment_id},
    UpdateExpression="SET #status = :new_status, updated_at = :now",
    ConditionExpression="#status = :expected_status",
    ExpressionAttributeNames={"#status": "status"},
    ExpressionAttributeValues={
        ":new_status": "deploying",
        ":expected_status": "building",
        ":now": datetime.utcnow().isoformat(),
    },
)
```

Valid transitions are enforced at the application layer with DynamoDB conditional writes as a safety net:

```
Deployment:  queued → building → configuring → deploying → running → stopped
                 ↘ failed (from any state)
                 ↗ rolling_back → rolled_back (from running/deploying)
```

### 16.6 Cost Estimation Summary

| Table | Estimated Monthly Cost (1000 users, on-demand) |
|-------|:-----------------------------------------------:|
| credential-metadata | < $5 (low traffic) |
| deployments | ~ $10 |
| deployment-versions | ~ $5 |
| notifications | ~ $15 |
| admin-messages | < $2 |
| audit-events | ~ $120 (highest -- append-heavy, 3 GSIs) |
| workspace-memory | ~ $10 |
| monitoring-metrics | ~ $20 |
| cost-counters | ~ $60 (very high write rate from metering) |
| cost-aggregates | ~ $10 |
| copilot-sessions | ~ $15 |
| audit-config | < $1 |
| budgets | < $2 |
| pricing-entries | < $1 |
| notification-preferences | < $1 |
| **Total** | **~ $277/month** |

This aligns with the $290 estimate in the technology selection document, which includes DynamoDB Streams overhead.
