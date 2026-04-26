# Component Model: Workspace Service

## 1. Overview

Manages Workspaces — the top-level organizational containers that group MOBs and global resources for complex task orchestration. Handles global Memory, model validation configuration, and observability settings.

## 2. Mapped User Stories

- **EP-05**: US-0501 (create workspace), US-0502 (global Memory), US-0503 (model validation), US-0504 (observability), US-0505 (resource overview)

## 3. Responsibilities

1. **Workspace Lifecycle**: create, edit, delete Workspaces; manage MOB associations.
2. **Global Memory**: configure and manage cross-MOB state (progress, shared variables).
3. **Model Validation Resources**: configure evaluation models, criteria, benchmark datasets, validation rules.
4. **Observability Targets**: configure metric collection, log levels, alert rules, tracing.
5. **Resource Overview**: aggregate status from MOBs, deployed systems, and global resources.
6. **Quota Enforcement**: enforce Workspace count limits per user.

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| Database | Aurora PostgreSQL — workspace definitions, configs |
| State Store | DynamoDB — global Memory runtime state (high write throughput) |
| Object Storage | S3 — benchmark datasets, validation scripts |
| Cache | ElastiCache Redis — overview panel data |

## 5. API Surface

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/workspaces | List user's workspaces | US-0501 |
| POST | /api/v1/workspaces | Create workspace | US-0501 |
| GET | /api/v1/workspaces/:id | Get workspace detail | US-0501 |
| PUT | /api/v1/workspaces/:id | Update workspace | US-0501 |
| DELETE | /api/v1/workspaces/:id | Delete workspace | US-0501 |
| PUT | /api/v1/workspaces/:id/mobs | Set MOB assignments | US-0501 |
| GET | /api/v1/workspaces/:id/memory | Get global Memory state | US-0502 |
| PUT | /api/v1/workspaces/:id/memory/config | Configure global Memory | US-0502 |
| DELETE | /api/v1/workspaces/:id/memory | Clear global Memory | US-0502 |
| PUT | /api/v1/workspaces/:id/validation | Configure validation resources | US-0503 |
| POST | /api/v1/workspaces/:id/validation/benchmark | Upload benchmark dataset | US-0503 |
| PUT | /api/v1/workspaces/:id/observability | Configure observability | US-0504 |
| GET | /api/v1/workspaces/:id/overview | Get resource overview panel | US-0505 |

## 6. Data Model

```
Workspace {
  id: UUID (PK)
  user_id: UUID (FK → User)
  name: String
  description: Text
  business_scenario: Text
  status: Enum(active, archived)
  created_at, updated_at: Timestamp
}

WorkspaceMOB {
  workspace_id: UUID (FK → Workspace)
  mob_id: UUID (FK → MOB)
  added_at: Timestamp
}

WorkspaceMemoryConfig {
  workspace_id: UUID (PK, FK → Workspace)
  enabled: Boolean
  max_capacity_tokens: BigInt
  concurrency_control: Enum(optimistic_locking, version_number)
}

WorkspaceValidationConfig {
  workspace_id: UUID (PK, FK → Workspace)
  eval_model_id: String?       // Bedrock model for evaluation
  eval_criteria: JSONB         // { accuracy, relevance, safety, format }
  benchmark_dataset_s3_key: String?
  validation_rules: JSONB[]    // [{ type: "regex|json_schema|script", definition }]
  validation_mode: Enum(synchronous, asynchronous)
}

WorkspaceObservabilityConfig {
  workspace_id: UUID (PK, FK → Workspace)
  metrics_enabled: Boolean
  log_level: Enum(debug, info, warn, error)
  alert_rules: JSONB[]        // [{ metric, operator, threshold, channels }]
  tracing_enabled: Boolean
  cloudwatch_namespace: String?
  webhook_url: String?
}
```

## 7. Global Memory Runtime Architecture

```
Write path:
  MOB Agent → Workspace Service API → DynamoDB (conditional write with version)
  
Read path:
  MOB Agent → Workspace Service API → DynamoDB → response
  (or Redis cache for hot reads)

Visualization:
  BFF → Workspace Service → DynamoDB scan → formatted timeline
```

Global Memory entries are stored as versioned key-value pairs in DynamoDB with optimistic concurrency control.

## 8. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `WorkspaceCreated` | New workspace | Audit |
| `WorkspaceUpdated` | Config change | Audit |
| `WorkspaceDeleted` | Workspace removed | Deployment Service (stop systems), Audit |
| `ObservabilityConfigChanged` | Alert rules updated | Monitoring & Alerting |

## 9. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 0.5 vCPU / 1GB |
| Min / Max tasks | 2 / 6 |
