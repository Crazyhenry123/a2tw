# Component Model: Deployment & Runtime Service

## 1. Overview

Transforms confirmed system proposals into deployable artifacts and manages the deployment lifecycle on Amazon AgentCore. Handles build pipelines, versioning, canary deployments, rollbacks, and runtime endpoint management.

## 2. Mapped User Stories

- **EP-06**: US-0604 (build & deploy), US-0605 (iterate & rollback)

## 3. Responsibilities

1. **Build Pipeline**: generate Agent orchestration configs, communication protocols, data pipelines from proposals.
2. **Resource Binding**: bind knowledge bases, tools, Memory, Harness, and guardrails to the deployment artifact.
3. **AgentCore Deployment**: package and deploy to Amazon AgentCore.
4. **Version Management**: track deployment versions, enable rollback to any prior version.
5. **Canary Deployment**: support gradual traffic shifting to new versions.
6. **Endpoint Management**: manage API endpoints and conversation entry points for deployed systems.
7. **Health Monitoring Handoff**: register deployed systems with Monitoring Service.

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| Database | DynamoDB — deployment records, version history (high-write) |
| Object Storage | S3 — deployment artifacts, orchestration configs |
| Task Queue | SQS — build pipeline stages |
| Orchestration | AWS Step Functions — multi-step build/deploy workflow |
| Target Platform | Amazon AgentCore SDK |

## 5. API Surface

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/deployments | List user's deployments | US-0604 |
| GET | /api/v1/deployments/:id | Get deployment detail + endpoint | US-0604 |
| GET | /api/v1/deployments/:id/versions | List deployment versions | US-0605 |
| POST | /api/v1/deployments/:id/rollback | Rollback to specific version | US-0605 |
| GET | /api/v1/deployments/:id/status | Get real-time build/deploy status | US-0604 |
| POST | /api/v1/deployments/:id/canary | Configure canary deployment | US-0605 |
| GET | /api/v1/deployments/:id/diff | Compare two versions | US-0605 |
| POST | /api/v1/deployments/:id/emergency-stop | Emergency halt: revoke Workload Token, disable Gateway targets, pause Runtime | US-0604 |

### Internal APIs

| Method | Description | Callers |
|--------|-------------|---------|
| `TriggerBuild(proposalId)` | Start build pipeline from confirmed proposal | System Generator |

## 6. Build & Deploy Pipeline (Step Functions)

```
BuildRequested event
    │
    ▼
┌─ Step 1: Generate Orchestration Config ─┐
│  Read proposal → generate agent configs  │
│  + communication protocols + data pipes   │
└────────────────┬────────────────────────┘
                 ▼
┌─ Step 2: Configure AgentCore Identity ──┐
│  Create/update Workload Identities       │
│  Store tool credentials in Token Vault   │
│  Configure OAuth providers for targets   │
└────────────────┬────────────────────────┘
                 ▼
┌─ Step 3: Configure AgentCore Gateway ───┐
│  Create Workspace Gateway (if new)       │
│  Register tool targets (Lambda, MCP,     │
│    OpenAPI endpoints)                    │
│  SynchronizeGatewayTargets               │
│  Deploy Interceptors (logging, PII,      │
│    metering)                             │
└────────────────┬────────────────────────┘
                 ▼
┌─ Step 4: Configure AgentCore Policy ────┐
│  Translate Guardrails + Harness →        │
│    Cedar policies                        │
│  Merge: org → workspace → MOB → agent    │
│  AttachPolicy to Gateway                 │
└────────────────┬────────────────────────┘
                 ▼
┌─ Step 5: Bind Resources ────────────────┐
│  Attach knowledge bases (KB Service)     │
│  Attach Memory references                │
│  Publish agents + tools to AgentCore     │
│    Registry                              │
└────────────────┬────────────────────────┘
                 ▼
┌─ Step 6: Validate ──────────────────────┐
│  Schema validation of all configs        │
│  Dependency check (resources, Gateway    │
│    targets, policies all exist)          │
│  Dry-run Cedar policy evaluation         │
│                                          │
│  Sub-step 6a: System Prompt Security     │
│    Scanning                              │
│  ├── LLM-based injection detection:     │
│  │   invoke a separate Bedrock model to  │
│  │   evaluate each agent's system prompt │
│  │   for adversarial intent, hidden      │
│  │   instructions, or manipulation       │
│  ├── Pattern-based scanning: match       │
│  │   against known injection patterns,   │
│  │   encoded payloads (base64, hex,      │
│  │   unicode), and exfiltration          │
│  │   instructions                        │
│  ├── Scan all Skill prompt templates     │
│  │   referenced by the deployment        │
│  ├── BLOCK deployment if any scan fails; │
│  │   require explicit admin override to  │
│  │   proceed                             │
│  └── Record scan results (pass/fail,     │
│      findings, model confidence) in      │
│      audit trail                         │
└────────────────┬────────────────────────┘
                 ▼
┌─ Step 7: Package & Deploy ──────────────┐
│  Bundle into AgentCore deployment format │
│  Upload artifact to S3                   │
│  Call AgentCore Runtime Deploy API        │
│  Bind Gateway to Runtime                 │
│  Wait for health check pass              │
│  Register endpoint                       │
└────────────────┬────────────────────────┘
                 ▼
┌─ Step 8: Post-Deploy ───────────────────┐
│  Register with Monitoring Service        │
│  Subscribe to Gateway CloudWatch metrics │
│  Record deployment version               │
│  Notify user                             │
└─────────────────────────────────────────┘

Each step emits progress events → BFF → WebSocket → Animation
Failure at any step: log error, rollback Gateway/Policy changes, notify user
```

### 6.5 Emergency Stop Mechanism

**Endpoint**: `POST /api/v1/deployments/:id/emergency-stop`

Provides an immediate kill switch for any deployed agent system. Upon invocation, three actions execute in parallel:

1. **AgentCore Identity**: Revoke the Workload Token for the deployment, preventing the agent from authenticating to any tool or service.
2. **AgentCore Gateway**: Disable all Gateway targets associated with the deployment, blocking all outbound tool invocations.
3. **AgentCore Runtime**: Pause the Runtime, halting agent execution.

**SLA**: All three actions must complete within 30 seconds of invocation.

**Access control**:
- Users can emergency-stop their own deployed systems.
- Admins can emergency-stop any system in the organization.

**Auto-trigger**: The emergency stop can be wired to Monitoring Service alerts for critical anomalies, including:
- Token burn rate exceeding 10x the configured budget ceiling.
- Repeated Cedar policy denials indicating the agent is probing unauthorized resources.
- Anomalous tool invocation patterns flagged by the Monitoring Service.

**Audit**: Every emergency stop is logged with the reason, the initiator (user, admin, or automated alert), timestamp, and the state of all three subsystems before and after the stop. Events are published to EventBridge and recorded in the Audit Service.

### 6.6 Compensating Transactions (Saga Rollback)

The 8-step deploy pipeline can fail at any step. Step Functions implements a **saga pattern**: each step defines a compensating action that undoes its side effects. On failure, compensating actions execute in reverse order from the failed step back to Step 2 (Step 1 generates read-only config and needs no rollback).

| Step | Forward Action | Compensating Action |
|------|---------------|---------------------|
| Step 2 (Identity) | Create Workload Identities, store Token Vault credentials | Delete Workload Identities created; remove Token Vault credentials |
| Step 3 (Gateway) | Create/update Gateway, register tool targets | Remove Gateway targets added; delete Gateway if newly created |
| Step 4 (Policy) | Translate guardrails to Cedar, attach to Gateway | Detach Cedar policies attached in this deployment |
| Step 5 (Resources) | Publish agents + tools to AgentCore Registry | Unpublish entries from AgentCore Registry |
| Step 7 (Deploy) | Package, upload artifact, deploy to AgentCore Runtime | Terminate AgentCore Runtime instance; delete uploaded artifacts from S3 |

**Implementation**: each Step Functions state has a `Catch` block that triggers its compensating Lambda. On failure at step N, the workflow:

1. Executes the compensating action for step N (if the step partially completed).
2. Walks backward through steps N-1 ... 2, executing each compensating action.
3. Emits a `DeploymentRollbackExecuted` event with details of which steps were rolled back, including per-step success/failure status.
4. Sets the deployment status to `failed` and notifies the user with the root cause and rollback summary.

**Idempotency**: all compensating actions are idempotent — safe to retry on transient failures. Each compensating Lambda checks current state before acting (e.g., "delete Gateway target" is a no-op if the target does not exist). This ensures the saga converges to a clean state even if the rollback itself experiences partial failures.

## 7. Data Model

```
Deployment {
  id: UUID (PK)
  workspace_id: UUID
  user_id: UUID
  proposal_id: UUID
  current_version: Int
  status: Enum(building, deploying, active, degraded, stopped, failed)
  endpoint_url: String?
  agentcore_runtime_id: String?   // AgentCore Runtime resource
  agentcore_gateway_id: String?   // AgentCore Gateway for this Workspace
  agentcore_registry_ids: String[] // Published entries in Registry
  created_at, updated_at: Timestamp
}

DeploymentVersion {
  deployment_id: UUID (PK)
  version: Int (SK)
  proposal_id: UUID
  artifact_s3_key: String
  config_snapshot: JSONB   // Full resolved configuration
  status: Enum(building, deployed, rolled_back, failed)
  traffic_percentage: Int  // For canary (0-100)
  deployed_at: Timestamp
  build_duration_ms: Int
}
```

## 8. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `BuildStarted` | Pipeline begins | BFF (animation phase 3) |
| `BuildStepCompleted` | Each pipeline step | BFF (progress updates) |
| `BuildFailed` | Pipeline error | Notification, BFF |
| `DeploymentSucceeded` | AgentCore healthy | Monitoring, Notification, BFF (animation phase 4) |
| `DeploymentFailed` | AgentCore deployment error | Notification, BFF |
| `DeploymentRolledBack` | Version rollback | Monitoring, Audit, Notification |
| `DeploymentStopped` | System stopped | Monitoring, Audit |

## 9. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 1 vCPU / 2GB |
| Min / Max tasks | 2 / 8 (scales with build load) |
| Step Functions | Standard workflow (up to 1 year execution) |
