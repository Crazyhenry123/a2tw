# Component Model: Agent Management Service

## 1. Overview

Manages the full lifecycle of individual AI assistant Agents — creation, configuration, Skill binding, Harness settings, status tracking, and deletion.

## 2. Mapped User Stories

- **EP-03**: US-0301 (create agent), US-0302 (configure skills), US-0303 (configure harness), US-0306 (list/manage agents)

## 3. Responsibilities

1. **Agent CRUD**: create agents from templates or custom definitions, edit, duplicate, delete.
2. **Skill Binding**: associate/dissociate Skills with agents, validate compatibility.
3. **Harness Configuration**: manage input/output specs, timeout, retry, behavioral boundaries per agent.
4. **Template Management**: maintain predefined role templates (Data Analyst, Software Engineer, etc.).
5. **Workload Identity**: create AgentCore Workload Identity per agent (via AgentCore Adapter) for runtime authentication.
6. **Status Tracking**: track agent readiness — configuration completeness and health.
7. **Quota Enforcement**: check user quotas before creation via Identity & Access Service.

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| ORM | SQLAlchemy 2.0 (async) |
| Database | Aurora PostgreSQL |
| Cache | ElastiCache Redis — template catalog |

## 5. API Surface

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/agents | List user's agents (filterable) | US-0306 |
| POST | /api/v1/agents | Create agent | US-0301 |
| GET | /api/v1/agents/:id | Get agent detail | US-0306 |
| PUT | /api/v1/agents/:id | Update agent | US-0306 |
| POST | /api/v1/agents/:id/duplicate | Duplicate agent | US-0306 |
| DELETE | /api/v1/agents/:id | Delete agent | US-0306 |
| PUT | /api/v1/agents/:id/skills | Set agent's skill list | US-0302 |
| GET | /api/v1/agents/:id/skills/compatibility | Check skill compatibility | US-0302 |
| PUT | /api/v1/agents/:id/harness | Update harness config | US-0303 |
| GET | /api/v1/agent-templates | List predefined templates | US-0301 |

## 6. Data Model

```
Agent {
  id: UUID (PK)
  user_id: UUID (FK → User)
  name: String
  description: String
  role_type: Enum(data_analyst, software_engineer, test_engineer, 
                  business_analyst, custom)
  model_id: String  // Bedrock model ID
  system_prompt: Text
  workload_identity_id: String?  // AgentCore Workload Identity reference
  status: Enum(draft, ready, running, error, disabled)
  created_at, updated_at: Timestamp
}

AgentSkillBinding {
  agent_id: UUID (FK → Agent)
  skill_id: UUID (FK → Skill)  // In Skill Registry
  bound_at: Timestamp
}

AgentHarness {
  agent_id: UUID (PK, FK → Agent)
  input_spec: JSONB   // { format, max_length, required_fields, validation_rules }
  output_spec: JSONB  // { format, max_length, required_fields, template }
  tool_failure: JSONB // { max_retries, retry_interval_ms, fallback_strategy }
  timeout: JSONB      // { step_timeout_ms, total_timeout_ms }
  boundaries: JSONB   // { prohibited_actions[], resource_whitelist[] }
}

AgentTemplate {
  id: UUID (PK)
  name: String
  role_type: Enum
  default_system_prompt: Text
  recommended_skill_ids: UUID[]
  recommended_tools: String[]
  default_harness: JSONB
}
```

## 7. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `AgentCreated` | New agent created | Audit, Notification |
| `AgentUpdated` | Config change | Audit |
| `AgentDeleted` | Agent removed | MOB Orchestration (cascade check), Audit |
| `AgentSkillsChanged` | Skills added/removed | Audit |
| `AgentStatusChanged` | Status transition | Monitoring, Notification |

## 8. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 0.5 vCPU / 1GB |
| Min / Max tasks | 2 / 6 |
