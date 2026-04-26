# Component Model: Guardrail Service

## 1. Overview

Manages safety guardrail definitions, templates, and enforcement for all AI components — input filtering, output review, and Agent behavioral boundaries. Integrates with Amazon Bedrock Guardrails for native model-level protections and provides custom rule evaluation.

## 2. Mapped User Stories

- **EP-07**: US-0701 (input guardrails), US-0702 (output guardrails), US-0703 (behavioral guardrails), US-0704 (template management)

## 3. Responsibilities

### Content Guardrails (managed by this service + Bedrock Guardrails API)

1. **Input Content Filtering**: PII detection/masking, topic restrictions, prompt injection protection, length limits.
2. **Output Content Review**: harmful/biased content detection, format compliance, data leakage prevention.
3. **Bedrock Guardrails Integration**: translate content rules to Bedrock Guardrails API format.

### Behavioral Guardrails (managed by this service, enforced by AgentCore Policy)

4. **Cedar Policy Management Plane**: translate behavioral guardrails (tool whitelists, rate limits, cost caps, sensitive op approval) into Cedar policies and sync to AgentCore Policy via the AgentCore Adapter.
5. **Policy Layering**: merge org-mandatory → workspace → MOB → agent policies into a coherent Cedar policy set per Gateway.

### Shared

6. **Template Management**: create, version, and share guardrail templates (organization-level + personal).
7. **Organization Enforcement**: ensure mandatory org-level guardrails cannot be bypassed (org Cedar policies always attached).
8. **Violation Tracking**: receive policy decision logs from AgentCore (via CloudWatch/CloudTrail) and aggregate violations for audit and auto-pause.

### What Moved to AgentCore

| Capability | Now Handled By |
|-----------|---------------|
| Tool whitelist enforcement at runtime | AgentCore Policy (Cedar `permit/forbid` rules) |
| Tool parameter validation at runtime | AgentCore Policy (Cedar conditions on input) |
| Resource scope restriction at runtime | AgentCore Policy (Cedar resource scoping) |
| Tool-level rate limiting at runtime | AgentCore Gateway Interceptors |
| Credential injection for tool calls | AgentCore Gateway + Identity Token Vault |

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| Database | Aurora PostgreSQL — guardrail definitions, templates |
| Evaluation Engine | Custom rule engine + Bedrock Guardrails API |
| Cache | ElastiCache Redis — hot guardrail configs (called per LLM invocation) |

## 5. API Surface

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/guardrails | List guardrail configs | US-0701-0703 |
| POST | /api/v1/guardrails | Create guardrail config | US-0701-0703 |
| PUT | /api/v1/guardrails/:id | Update guardrail config | US-0701-0703 |
| DELETE | /api/v1/guardrails/:id | Delete guardrail config | US-0701-0703 |
| GET | /api/v1/guardrail-templates | List templates | US-0704 |
| POST | /api/v1/guardrail-templates | Create template | US-0704 |
| PUT | /api/v1/guardrail-templates/:id | Update template | US-0704 |
| POST | /api/v1/admin/guardrail-templates | Create org-level mandatory template | US-0704 |

### Internal APIs (gRPC)

| Method | Description | Callers |
|--------|-------------|---------|
| `EvaluateInput(content, guardrailIds)` | Check input content against content guardrails | System Generator, Deployment Runtime |
| `EvaluateOutput(content, guardrailIds)` | Check output content against content guardrails | System Generator, Deployment Runtime |
| `GetEffectiveContentGuardrails(agentId)` | Resolve merged content guardrails (org + personal) | System Generator, Deployment Runtime |
| `SyncCedarPolicies(gatewayId)` | Translate all behavioral guardrails → Cedar and push to AgentCore Policy | Deployment Service |
| `GetCedarPolicyPreview(guardrailIds)` | Preview generated Cedar policies (for UI display) | BFF |

**Note**: `CheckBehavior` (tool-level authorization) is no longer an internal API — it is now enforced by AgentCore Policy at the Gateway level. Our service is the management plane; AgentCore is the enforcement plane.

## 6. Data Model

```
GuardrailConfig {
  id: UUID (PK)
  owner_id: UUID       // User or org admin
  owner_type: Enum(user, organization)
  scope_type: Enum(input, output, behavioral)
  name: String
  rules: JSONB         // Rule definitions (see below)
  is_mandatory: Boolean // Org-level cannot be bypassed
  created_at, updated_at: Timestamp
}

// Input rules example:
{
  "content_filters": [{ "type": "pii_detection", "action": "mask" }],
  "topic_restrictions": { "denied": ["politics", "religion"] },
  "injection_protection": { "enabled": true },
  "max_input_length": 10000
}

// Output rules example:
{
  "content_review": { "harmful": true, "bias": true, "misinformation": true },
  "format_compliance": { "schema": { ... } },
  "data_leakage_prevention": { "patterns": [...] },
  "max_retries_on_violation": 3
}

// Behavioral rules example:
{
  "tool_whitelist": ["search", "calculator", "code_interpreter"],
  "resource_scope": { "s3_paths": [...], "tables": [...] },
  "rate_limit": { "max_calls_per_minute": 60 },
  "cost_limit": { "max_tokens_per_task": 100000 },
  "sensitive_ops_require_approval": ["delete_data", "send_email"]
}

GuardrailTemplate {
  id: UUID (PK)
  name: String
  owner_id: UUID
  owner_type: Enum(user, organization)
  is_mandatory: Boolean
  input_rules: JSONB
  output_rules: JSONB
  behavioral_rules: JSONB
  version: Int
  reference_count: Int  // How many agents/systems use this
}

GuardrailViolation {
  id: UUID (PK)
  guardrail_id: UUID
  agent_id: UUID
  scope_type: Enum(input, output, behavioral)
  violation_detail: JSONB
  occurred_at: Timestamp
}
```

## 7. Evaluation Flows

### 7.1 Content Guardrails (still evaluated by this service)

```
LLM Invocation (input check):
  → GetEffectiveContentGuardrails(agentId) [Redis cache]
  → EvaluateInput(content, guardrails):
      ├── Local rule engine (regex, length, PII patterns)
      ├── Bedrock Guardrails API (content filters, topic deny)
      └── Custom injection detection
  → PASS → proceed to LLM
  → FAIL → return standardized rejection, log violation

LLM Response (output check):
  → EvaluateOutput(response, guardrails):
      ├── Content review (Bedrock Guardrails)
      ├── Format compliance (JSON Schema validation)
      └── Data leakage patterns
  → PASS → return to user
  → FAIL → retry LLM (up to max_retries) → still fails → human review trigger
```

### 7.2 Behavioral Guardrails (enforced by AgentCore, managed by this service)

```
Configuration time (when user edits guardrails):
  → User updates behavioral guardrail in UI
  → Guardrail Service translates to Cedar policies:
      ├── permit(principal, action, resource)
      │   when { resource.toolName in ["search", "calculator"] };
      ├── forbid(principal, action, resource)
      │   when { resource.toolName in ["delete_data"] }
      │   unless { context.human_approved == true };
      └── ...
  → AgentCore Adapter: AttachPolicy(gatewayId, cedarPolicies)

Runtime (agent tries to invoke a tool):
  → Agent → AgentCore Gateway → AgentCore Policy evaluates Cedar
  → PERMIT or DENY (no involvement from our Guardrail Service)
  → Policy decision logged to CloudWatch
  → Our Logging/Audit Service ingests CloudTrail events
```

### 7.3 Hard Token Budget Enforcement

A real-time token budget tracker that hard-blocks LLM invocations when spending exceeds configured ceilings. This operates independently from Cedar policies (which handle tool authorization) and provides a financial safety net against runaway token consumption.

**Implementation**: Deployed as a Gateway Interceptor that executes on every Bedrock model invocation, before the request reaches the LLM.

**Token counter storage**: Running token counters are maintained in ElastiCache Redis using atomic `INCREMENT` operations. Counters are keyed per agent, per user, per task, and per workspace, enabling budget enforcement at multiple granularity levels.

**Pre-invocation check flow**:

```
Bedrock model invocation request enters Gateway:
  → Budget Interceptor fires:
      1. Estimate tokens for the pending request (prompt tokens from content length)
      2. Read current_usage from Redis (agent + user + workspace counters)
      3. Check: current_usage + estimated_tokens <= budget_ceiling
         ├── PASS → allow invocation, after response: INCREMENT counters
         │          with actual token usage (prompt + completion)
         └── FAIL → hard-block the invocation:
                    ├── Return budget_exceeded error to the agent
                    ├── Emit BudgetCeilingReached event to EventBridge
                    └── Log violation with agent_id, user_id, workspace_id,
                        current_usage, ceiling, and estimated_tokens
```

**Budget ceiling hierarchy**: Ceilings are configurable at four levels, and the most restrictive ceiling applies:
- **Agent level**: per-agent budget set during agent configuration.
- **MOB level**: aggregate budget for a multi-agent system (all agents in the MOB share the ceiling).
- **Workspace level**: total budget across all agents and MOBs in a workspace.
- **User level**: total budget across all of a user's deployments.

**Admin org-wide maximum**: Organization admins can set an absolute maximum ceiling that no agent, MOB, workspace, or user budget can exceed, regardless of individual configuration.

**Integration with Cost Intelligence Service**: Budget thresholds (e.g., 80%, 90% of ceiling) trigger warning events consumed by the Cost Intelligence Service, enabling proactive alerts before hard-blocks occur. The Cost Intelligence Service can also recommend ceiling adjustments based on historical usage patterns.

## 8. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `GuardrailViolation` | Rule triggered | Audit, Monitoring |
| `AgentAutoPaused` | Violation threshold exceeded | Notification, Admin & Governance |
| `GuardrailTemplatePublished` | Org template created | Audit |

## 9. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 1 vCPU / 2GB (evaluation engine is latency-critical) |
| Min / Max tasks | 3 / 12 (scales with LLM invocation volume) |
| Latency target | < 50ms for cached local rules, < 200ms with Bedrock |

### 9.1 Runtime Language Recommendation (Evaluation Hot Path)

Content guardrail evaluation (`EvaluateInput` / `EvaluateOutput`) is on the **hot path for every LLM invocation** — it adds latency to every agent interaction. The evaluation engine's performance directly impacts perceived agent responsiveness.

| Phase | Runtime | Expected p99 Latency (cached local rules) | Notes |
|-------|---------|------------------------------------------|-------|
| **Phase 1** (current) | Python 3.12 / FastAPI | ~80ms | Acceptable at launch. Python framework overhead is 5-15ms per request before rule evaluation begins. |
| **Phase 3** (target) | Go (`net/http` + gRPC) or Rust (`axum` + `tonic`) | <20ms | Evaluate rewriting the evaluation engine in a compiled language to eliminate framework overhead and GC pauses. |

**Decision criteria for Phase 3 migration**:
- Trigger: evaluation volume exceeds **1,000 requests/second** or p99 latency exceeds **50ms** under production load.
- Go is the preferred first option (simpler migration path, strong gRPC ecosystem, team familiarity likely higher).
- Rust is the fallback if Go cannot meet the <20ms target due to GC pauses at high concurrency.

**Scope of rewrite**: only the evaluation engine (local rule matching, PII pattern detection, injection scoring) moves to Go/Rust. The **management plane** (CRUD APIs for guardrail configs, Cedar policy translation, template management) remains in Python — it is not latency-critical and benefits from faster development velocity.
