# Component Model: AgentCore Integration Layer

## 1. Overview

Amazon Bedrock AgentCore provides four managed platform services — **Identity**, **Gateway**, **Policy**, and **Registry** — that collectively handle agent identity, tool access, authorization, and discovery. Rather than building these capabilities from scratch, our platform delegates to AgentCore for the agent-to-tool plane while retaining our domain services for the user-to-platform plane.

This document defines how each AgentCore component integrates into our architecture and which responsibilities shift from custom services to managed infrastructure.

## 2. AgentCore Component Summary

```
┌─────────────────────────────────────────────────────────────────────┐
│                    AgentCore Managed Stack                           │
│                                                                     │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────┐  ┌───────────┐│
│  │  AgentCore   │  │  AgentCore   │  │ AgentCore  │  │ AgentCore ││
│  │  Identity    │  │  Gateway     │  │  Policy    │  │ Registry  ││
│  │              │  │              │  │            │  │           ││
│  │ - Workload   │  │ - MCP proxy  │  │ - Cedar    │  │ - Tool    ││
│  │   identities │  │ - Tool route │  │   policies │  │   catalog ││
│  │ - Token Vault│  │ - Credential │  │ - Default  │  │ - MCP     ││
│  │ - OAuth flows│  │   injection  │  │   deny     │  │   servers ││
│  │ - Delegation │  │ - Semantic   │  │ - Per-call │  │ - Approval││
│  │              │  │   search     │  │   evaluate │  │   workflow││
│  └──────┬───────┘  └──────┬───────┘  └─────┬──────┘  └─────┬─────┘│
│         │                 │                │               │       │
│         └────────┬────────┴────────┬───────┴───────┬───────┘       │
│                  │     Agent-to-Tool Plane          │               │
└──────────────────┼──────────────────────────────────┼───────────────┘
                   │                                  │
┌──────────────────┼──────────────────────────────────┼───────────────┐
│                  │   Our Platform Services           │               │
│                  ▼                                   ▼               │
│  ┌──────────────────┐                 ┌──────────────────────┐      │
│  │ AgentCore Adapter │                │   Domain Services    │      │
│  │ Service           │◄──────────────►│ (Agent, Skill, MOB,  │      │
│  │                   │   sync/manage  │  Workspace, Deploy)  │      │
│  └──────────────────┘                 └──────────────────────┘      │
│              User-to-Platform Plane                                  │
└─────────────────────────────────────────────────────────────────────┘
```

## 3. Two-Plane Architecture

The introduction of AgentCore creates a clean separation between two planes:

| Plane | Scope | Managed By | Auth Model |
|-------|-------|-----------|------------|
| **User-to-Platform** | Users interact with our UI, configure agents, manage workspaces | Our API Gateway + Domain Services | Cognito JWT + RBAC |
| **Agent-to-Tool** | Running agents invoke tools, access external APIs, retrieve knowledge | AgentCore Gateway + Policy + Identity | Workload Identity + Cedar Policies |

This means:
- **Users configure** tools, agents, and policies through our services (write path).
- **Agents execute** tool invocations through AgentCore Gateway (runtime path).
- Our services are the **control plane**; AgentCore is the **data plane** for agent execution.

## 4. AgentCore Identity Integration

### 4.1 What Moves to AgentCore Identity

| Capability | Before (Custom) | After (AgentCore Identity) |
|-----------|-----------------|---------------------------|
| Agent credentials for tool access | Secrets Manager (custom) | Token Vault (managed, KMS-encrypted) |
| OAuth flow orchestration for tools | Custom implementation | Native 2LO/3LO support |
| Agent workload identity | None (agents ran under service IAM role) | Per-agent Workload Identity with SLR |
| User delegation to agents | Custom token passing | Zero-trust delegation (user token → workload token) |

### 4.2 What Stays in Our Services

| Capability | Service | Reason |
|-----------|---------|--------|
| User's AWS account credentials (AKSK) | Credential & Resource Service | These are user-level credentials for resource discovery, not agent-to-tool credentials |
| User authentication (SSO/OIDC) | Identity & Access Service | User-to-platform auth is our concern |
| RBAC (who can create agents/workspaces) | Identity & Access Service | Platform-level authorization |

### 4.3 Integration Pattern

```
User logs in (Cognito)
    → Our Identity Service validates, extracts user context
    → User creates an Agent in our Agent Management Service
        → Agent Management calls AgentCore Identity:
            CreateWorkloadIdentity(agentId, userId)
        → Workload Identity ID stored alongside Agent record

Agent executes at runtime (on AgentCore Runtime):
    → AgentCore Identity issues Workload Token (scoped to agent's permissions)
    → Agent presents Workload Token to Gateway
    → Gateway validates token, extracts claims
    → Policy engine evaluates Cedar policies using claims
    → Gateway injects target credentials from Token Vault
    → Tool invocation proceeds
```

### 4.4 Token Vault Usage

When a user configures tool credentials (e.g., OAuth client for a SaaS API, API key for a data service):

```
User configures tool credential in our UI
    → Skill Registry Service validates credential format
    → Calls AgentCore Identity: StoreCredential(credentialId, value, metadata)
    → AgentCore Identity encrypts with KMS, stores in Token Vault
    → Credential reference (not value) stored in our Skill/Agent config
    → At runtime: Gateway retrieves from Token Vault, injects into MCP request
```

## 5. AgentCore Gateway Integration

### 5.1 What Moves to AgentCore Gateway

| Capability | Before (Custom) | After (AgentCore Gateway) |
|-----------|-----------------|--------------------------|
| Tool invocation routing | Custom tool executor in Deployment Runtime | Gateway MCP proxy |
| Tool credential injection | Custom credential fetching | Gateway + Identity automatic injection |
| Tool discovery (runtime) | Static config per agent | Semantic search across tool catalog |
| MCP server management | Not supported | Native MCP server hosting + proxying |
| API-to-MCP translation | Not applicable | Auto-convert REST/Lambda/OpenAPI → MCP tools |

### 5.2 Gateway Architecture in Our Platform

```
Per Workspace: 1 AgentCore Gateway instance
    ├── Gateway Targets (MCP servers and tool endpoints):
    │   ├── Lambda-backed custom Skills (our Skill artifacts)
    │   ├── OpenAPI-defined external tools
    │   ├── MCP servers (stateful, for complex tools)
    │   └── Bedrock Knowledge Base retrieval endpoints
    │
    ├── Gateway Interceptors (Lambda-based):
    │   ├── Request logging → our Logging Service
    │   ├── Rate limiting enforcement
    │   ├── PII detection on tool inputs
    │   └── Cost tracking (token metering)
    │
    └── Inbound Auth: AgentCore Identity (Workload Token validation)
```

### 5.3 Tool Registration Flow

When a user creates or configures a Skill (tool-type):

```
User creates tool-type Skill in our Skill Registry UI
    → Skill Registry Service stores definition (our DB)
    → After approval:
        → Skill Registry calls AgentCore Registry:
            PublishTool(skillId, definition, mcpSchema)
        → Skill Registry calls AgentCore Gateway:
            CreateGatewayTarget(gatewayId, skillId, targetConfig)
            SynchronizeGatewayTargets(gatewayId)
    → Tool is now discoverable and invocable by agents in that Workspace
```

### 5.4 Gateway per Workspace vs. Shared Gateway

**Decision: One Gateway per Workspace.**

Rationale:
- Cedar policies are per-gateway — Workspace-scoped policies are cleaner.
- Tool sets vary per Workspace (different MOBs, different Skills).
- Isolates tool access between Workspaces (security boundary).
- Cost is manageable — Gateway is serverless, no idle cost.

### 5.5 Per-User Tool Credential Isolation

In shared Workspaces where multiple users deploy agents through the same Gateway, tool credentials must be strictly isolated per user. Without this control, User A's agent could potentially access tool credentials belonging to User B.

**Workload Identity carries `owner_id`**: When a Workload Identity is created for an agent, the owning user's ID is embedded as a JWT claim (`owner_id`) in the Workload Token. This claim is immutable and set at agent creation time by the Agent Management Service.

**Cedar policy enforcement**: A Cedar policy enforces owner alignment on every credential access:

```
permit(principal, action, resource)
  when { principal.owner_id == resource.credential_owner_id };
```

This policy is attached as an org-mandatory policy to every Gateway and cannot be overridden by workspace-level or agent-level policies.

**Tool target tagging**: When tool targets are registered in the Gateway (via `CreateGatewayTarget`), they are tagged with the registering user's ID (`credential_owner_id`). This tag is stored as metadata on the Gateway target and propagated to the Cedar policy evaluation context.

**Gateway Interceptor validation**: A dedicated Gateway Interceptor runs before credential injection on every tool invocation. It extracts the `owner_id` from the Workload Token and compares it against the `credential_owner_id` on the target. If there is a mismatch, the invocation is blocked before any credential is retrieved from the Token Vault.

**Outcome**: User A's agent in a shared Workspace cannot access User B's tool credentials, even if both agents invoke the same tool type. Each user's credentials are scoped exclusively to their own agents.

## 6. AgentCore Policy Integration

### 6.1 What Moves to AgentCore Policy

| Capability | Before (Custom) | After (AgentCore Policy) |
|-----------|-----------------|--------------------------|
| Tool whitelist enforcement | Guardrail Service (behavioral rules) | Cedar policy: `permit(agent, tool) when ...` |
| Tool parameter validation | Guardrail Service (behavioral rules) | Cedar policy with input conditions |
| Resource scope restriction | Guardrail Service (behavioral rules) | Cedar policy scoping |
| Rate limiting (tool-level) | Guardrail Service + Redis | Gateway Interceptor + Cedar |
| Sensitive operation approval | Guardrail Service (human review trigger) | Cedar `forbid` + Interceptor escalation |

### 6.2 What Stays in Guardrail Service

| Capability | Reason |
|-----------|--------|
| Input content filtering (PII, injection, topics) | Bedrock Guardrails API, not Cedar's scope |
| Output content review (harmful, biased) | Bedrock Guardrails API |
| Output format compliance | Application-layer validation |
| Data leakage prevention | Content-level, not tool-level |
| Guardrail template management UI | Our domain concern |

### 6.3 Guardrail Service → Cedar Policy Sync

Our Guardrail Service becomes the **management plane** for Cedar policies:

```
User configures behavioral guardrails in our UI:
    Tool whitelist: [search, calculator, code_interpreter]
    Cost limit: 100,000 tokens per task
    Sensitive ops requiring approval: [delete_data, send_email]
        │
        ▼
Guardrail Service translates to Cedar policies:
        │
        ├── permit(principal, action == Action::"tools/call", resource)
        │   when { resource.toolName in ["search", "calculator", "code_interpreter"] };
        │
        ├── forbid(principal, action == Action::"tools/call", resource)
        │   when { resource.toolName in ["delete_data", "send_email"] }
        │   unless { context.human_approved == true };
        │
        └── Calls AgentCore Policy:
                AttachPolicy(gatewayId, cedarPolicies)
```

### 6.4 Policy Layering

```
Request enters Gateway:

    Layer 1: IAM (coarse) — Can this AWS principal invoke this Gateway?
        │
    Layer 2: AgentCore Identity (auth) — Is this Workload Token valid?
        │
    Layer 3: AgentCore Policy / Cedar (fine-grained):
        ├── Organization mandatory policies (from admin Guardrail templates)
        ├── Workspace-level policies (from Workspace guardrail config)
        ├── MOB-level policies (from MOB Harness)
        └── Agent-level policies (from Agent behavioral boundaries)
        │
    Layer 4: Gateway Interceptors (dynamic):
        ├── PII scrubbing on tool inputs
        ├── Cost metering
        └── Request logging
        │
    Tool execution proceeds (or is denied)
```

## 7. AgentCore Registry Integration

### 7.1 What Moves to AgentCore Registry

| Capability | Before (Custom) | After (AgentCore Registry) |
|-----------|-----------------|----------------------------|
| Tool discovery for agents at runtime | Static Skill binding per Agent | Registry semantic search across org tools |
| MCP server catalog | Not supported | Centralized MCP server registration |
| Skill approval workflow (for org distribution) | Skill Registry Service | Registry governance + our approval UI |
| Agent registration (for deployment) | Deployment Service | Registry agent catalog |

### 7.2 What Stays in Skill Registry Service

| Capability | Reason |
|-----------|--------|
| Skill creation UI / API | User experience layer |
| Skill definition storage (code, prompts, schemas) | Our domain data |
| Skill versioning | Our version management |
| User custom Skill creation & testing | Pre-approval workflow |
| Skill marketplace browsing UI | Our frontend concern |

### 7.3 Dual Registry Pattern

Our Skill Registry Service is the **authoring layer**; AgentCore Registry is the **runtime discovery layer**:

```
                 Authoring (our platform)                Runtime (AgentCore)
                ┌─────────────────────┐              ┌──────────────────────┐
User creates →  │  Skill Registry     │  ── sync ──> │  AgentCore Registry  │
                │  Service            │              │                      │
                │  - Skill CRUD       │              │  - Tool discovery    │
                │  - Versioning       │              │  - Semantic search   │
                │  - Approval mgmt    │              │  - MCP endpoint      │
                │  - Testing          │              │  - Governance        │
                └─────────────────────┘              └──────────────────────┘
                                                              │
                                                     Agent discovers tools
                                                     at runtime via MCP
```

Sync triggers:
- Skill approved → publish to Registry
- Skill delisted → remove from Registry
- Skill version updated → update Registry entry
- Org Skill published → publish to Registry with department scope

## 8. Revised Service Responsibility Matrix

| Service | Before | After (with AgentCore) |
|---------|--------|----------------------|
| **Credential & Resource** | Store all credentials (user AWS + tool creds) | Store user AWS credentials only; tool credentials → AgentCore Identity Token Vault |
| **Skill Registry** | Tool definitions + marketplace + approval | Authoring + approval + marketplace UI; sync approved tools to AgentCore Registry + Gateway |
| **Guardrail** | All guardrail evaluation (content + behavioral) | Content guardrails (Bedrock Guardrails API) + management plane for Cedar policies (synced to AgentCore Policy) |
| **Agent Management** | Agent CRUD + config | Agent CRUD + config + AgentCore Workload Identity creation |
| **MOB Orchestration** | Sandbox config (custom) | Sandbox config translated to Cedar policies + Gateway Interceptor rules |
| **Deployment & Runtime** | Build + deploy to AgentCore | Build + deploy + configure per-Workspace Gateway + attach policies + register in Registry |
| **Monitoring** | Custom metric ingestion | Augmented with CloudWatch metrics from Gateway/Policy (tool invocation counts, latency, denials) |
| **Logging** | Custom log pipeline | Augmented with Gateway Interceptor logs + Policy decision logs |
| **Audit** | Our EventBridge events | Augmented with CloudTrail events from AgentCore (tool invocations, policy decisions) |

## 9. Revised Deployment Pipeline

```
User confirms system proposal → Build pipeline:

    Step 1: Generate orchestration config (unchanged)

    Step 2: Configure AgentCore Identity
        → Create/update Workload Identities for each Agent
        → Store tool credentials in Token Vault
        → Configure OAuth providers for external tool access

    Step 3: Configure AgentCore Gateway
        → Create Gateway for Workspace (if not exists)
        → Register tool targets (Lambda Skills, MCP servers, OpenAPI endpoints)
        → SynchronizeGatewayTargets
        → Deploy Gateway Interceptors (logging, PII, metering)

    Step 4: Configure AgentCore Policy
        → Translate Guardrail + Harness configs to Cedar policies
        → Merge: org mandatory → workspace → MOB → agent policies
        → AttachPolicy to Gateway

    Step 5: Publish to AgentCore Registry
        → Register agents and tools
        → Set visibility/governance scope

    Step 6: Deploy to AgentCore Runtime
        → Deploy agent system with Gateway binding
        → Health check

    Step 7: Post-deploy (unchanged — register with Monitoring, notify user)
```

## 10. AgentCore Adapter Service

A thin internal service (or library shared across services) that encapsulates all AgentCore SDK interactions:

### Responsibilities

- Wrap AgentCore Identity, Gateway, Policy, and Registry API calls.
- Handle retries, error mapping, and idempotency.
- Provide consistent event emission for AgentCore operations.
- Abstract AgentCore SDK versioning from domain services.

### API (internal, used by other services)

```
# Identity
createWorkloadIdentity(agentId, userId) → WorkloadIdentityId
storeToolCredential(credentialId, value, metadata) → void
deleteToolCredential(credentialId) → void
configureOAuthProvider(providerId, config) → void

# Gateway
createGateway(workspaceId, config) → GatewayId
addGatewayTarget(gatewayId, target) → TargetId
removeGatewayTarget(gatewayId, targetId) → void
syncGatewayTargets(gatewayId) → void
deployInterceptor(gatewayId, interceptorConfig) → void

# Policy
attachCedarPolicies(gatewayId, policies[]) → void
detachCedarPolicies(gatewayId, policyIds[]) → void
translateGuardrailToCedar(guardrailConfig) → CedarPolicy[]

# Registry
publishTool(toolDefinition) → RegistryEntryId
publishAgent(agentDefinition) → RegistryEntryId
unpublish(entryId) → void
search(query, scope) → RegistryEntry[]
```

### Deployment

| Setting | Value |
|---------|-------|
| Type | Shared library (preferred) or sidecar service |
| If service: ECS Fargate | 0.25 vCPU / 0.5GB, 2-4 tasks |

## 11. Impact on Non-Functional Requirements

| Aspect | Impact |
|--------|--------|
| **Latency** | Tool invocations add Gateway hop (~10-20ms). Offset by removing custom credential fetching. |
| **Security** | Stronger: Cedar default-deny, Workload Identities, Token Vault with KMS. Eliminates custom credential handling for tools. |
| **Cost** | AgentCore Gateway/Identity/Policy are pay-per-use. Reduces custom compute for tool execution and credential management. |
| **Operational burden** | Reduced: no custom MCP server hosting, no custom OAuth flow code, no custom tool authorization engine. |
| **Vendor lock-in** | Increased coupling to AgentCore. Mitigated by Adapter pattern — AgentCore interactions isolated behind internal API. |
| **Observability** | Enhanced: CloudWatch + CloudTrail from AgentCore provide tool-level metrics and audit natively. |
