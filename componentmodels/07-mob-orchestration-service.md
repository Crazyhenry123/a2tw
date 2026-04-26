# Component Model: MOB Orchestration Service

## 1. Overview

Manages the creation and configuration of MOBs (Multi-agent Organization Blocks) — the collaborative Agent teams that form the building blocks of larger AI systems. Handles team composition, collaboration topology, knowledge base linking, Memory configuration, sandbox settings, and team-level Harness.

## 2. Mapped User Stories

- **EP-04**: US-0401 (create MOB), US-0402 (knowledge base), US-0403 (Memory), US-0404 (sandbox), US-0405 (Harness)

## 3. Responsibilities

1. **MOB Lifecycle**: create, edit, delete MOB teams; manage member Agent references.
2. **Collaboration Topology**: define Agent interaction patterns (serial, parallel, supervisor-executor).
3. **Knowledge Base Binding**: link MOBs to knowledge base resources (via Knowledge Base Service).
4. **Memory Configuration**: configure short-term, long-term, and shared blackboard Memory for the team.
5. **Sandbox Configuration**: define tool whitelists, resource limits, network/filesystem policies. At deployment time, sandbox configs are translated to Cedar policies and AgentCore Gateway Interceptor rules by the Guardrail Service.
6. **MOB-level Harness**: configure team-wide error correction, behavioral boundaries, escalation. At deployment, MOB-level Harness behavioral rules are merged with agent-level rules and translated to Cedar policies for AgentCore Policy enforcement.
7. **Dependency Tracking**: track which Agents are members of which MOBs (many-to-many).

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| Database | Aurora PostgreSQL |
| Cache | ElastiCache Redis — MOB config cache for runtime |

## 5. API Surface

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/mobs | List user's MOBs | US-0401 |
| POST | /api/v1/mobs | Create MOB | US-0401 |
| GET | /api/v1/mobs/:id | Get MOB detail | US-0401 |
| PUT | /api/v1/mobs/:id | Update MOB | US-0401 |
| DELETE | /api/v1/mobs/:id | Delete MOB | US-0401 |
| PUT | /api/v1/mobs/:id/members | Set member Agents | US-0401 |
| PUT | /api/v1/mobs/:id/topology | Set collaboration topology | US-0401 |
| PUT | /api/v1/mobs/:id/knowledge-bases | Link knowledge bases | US-0402 |
| PUT | /api/v1/mobs/:id/memory | Configure Memory settings | US-0403 |
| GET | /api/v1/mobs/:id/memory/usage | Get Memory usage stats | US-0403 |
| DELETE | /api/v1/mobs/:id/memory | Clear Memory | US-0403 |
| PUT | /api/v1/mobs/:id/sandbox | Configure sandbox | US-0404 |
| PUT | /api/v1/mobs/:id/harness | Configure MOB-level Harness | US-0405 |

## 6. Data Model

```
MOB {
  id: UUID (PK)
  user_id: UUID (FK → User)
  name: String
  description: Text
  target_task: Text
  topology_type: Enum(serial_pipeline, parallel, supervisor_executor, custom)
  topology_config: JSONB  // Custom topology graph definition
  status: Enum(draft, ready, active, error)
  created_at, updated_at: Timestamp
}

MOBMember {
  mob_id: UUID (FK → MOB)
  agent_id: UUID (FK → Agent)
  role_in_mob: String?  // e.g., "supervisor", "executor", "reviewer"
  execution_order: Int? // For serial pipelines
}

MOBKnowledgeBase {
  mob_id: UUID (FK → MOB)
  knowledge_base_id: UUID (FK → KnowledgeBase)
  access_scope: Enum(all_members, specific_agents)
  allowed_agent_ids: UUID[]?
}

MOBMemoryConfig {
  mob_id: UUID (PK, FK → MOB)
  short_term_enabled: Boolean
  long_term_enabled: Boolean
  shared_blackboard_enabled: Boolean
  max_capacity_tokens: BigInt
}

MOBSandboxConfig {
  mob_id: UUID (PK, FK → MOB)
  tool_whitelist: String[]
  cpu_limit: String    // e.g., "0.5"
  memory_limit_mb: Int
  execution_timeout_ms: Int
  network_policy: Enum(deny_all, allow_whitelisted, allow_all)
  allowed_domains: String[]?
  filesystem_paths: JSONB  // { read: [], write: [] }
}

MOBHarness {
  mob_id: UUID (PK, FK → MOB)
  output_validation_rules: JSONB
  retry_strategy: JSONB       // { max_retries, backoff }
  human_review_trigger: JSONB // Conditions that require human review
  prohibited_actions: String[]
  max_consecutive_errors: Int
  escalation_strategy: JSONB  // { action: "pause_and_notify" }
  communication_format: String
  deadlock_timeout_ms: Int
}
```

## 7. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `MOBCreated` | New MOB created | Audit |
| `MOBUpdated` | Config changed | Audit |
| `MOBDeleted` | MOB removed | Workspace Service (cascade check), Audit |
| `MOBMemberChanged` | Agents added/removed | Audit |

## 8. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 0.5 vCPU / 1GB |
| Min / Max tasks | 2 / 6 |
