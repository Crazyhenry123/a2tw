# Component Model: Platform Copilot Service

## 1. Overview

An always-available, context-aware conversational AI assistant embedded across the entire platform. The Copilot helps users navigate every stage of the platform — from onboarding and resource discovery to building agents, authoring skills, composing MOBs, configuring harness/guardrails, and handing off to the System Generator for final deployment.

**Key design principle**: the Copilot operates with a **hydrated user context snapshot** on every turn — it always knows the full state of the user's account, resources, agents, MOBs, workspaces, and deployed systems. The user never needs to repeat information or explain what they have.

## 2. Mapped User Stories

The Copilot cross-cuts nearly every user-side epic as an assistive layer:

| Epic | How the Copilot Helps |
|------|----------------------|
| EP-01 | Guide onboarding, explain profile fields |
| EP-02 | Advise on credential setup, explain discovered resources and model capabilities |
| EP-03 | Walk through agent creation, generate system prompts, recommend skills, configure harness |
| EP-04 | Recommend MOB composition and topology, configure knowledge bases and memory |
| EP-05 | Assess workspace readiness, suggest missing configs, configure observability |
| EP-06 | Pre-flight check before System Generator handoff; receive handoff back for iteration |
| EP-07 | Recommend guardrail configurations, explain Cedar policy implications |
| EP-08 | N/A (UI concerns) |
| EP-09 | Explain monitoring data, help interpret alerts, suggest remediation |
| EP-10 | Help read logs, explain errors, suggest fixes |

## 3. Responsibilities

1. **Context Hydration**: on every session start and periodically during conversation, fetch and cache a comprehensive snapshot of the user's entire account state.
2. **Conversational Guidance**: answer questions about platform concepts, best practices, and the user's specific configuration.
3. **Action Execution**: create, update, and configure platform resources (agents, skills, MOBs, workspaces, guardrails) by calling internal service APIs — always with user confirmation before writes.
4. **Prompt Crafting**: generate, improve, and evaluate system prompts for AI assistants.
5. **Skill Authoring Assistance**: help define skill schemas, write skill code/prompt templates, generate test cases.
6. **Harness & Guardrail Advisory**: recommend appropriate harness settings, behavioral boundaries, and guardrail configurations based on the agent's role and use case.
7. **MOB Composition**: suggest team compositions, topologies, and resource assignments based on the user's available agents and their capabilities.
8. **Readiness Assessment**: evaluate whether a workspace has everything needed for system generation and flag gaps.
9. **System Generator Handoff**: when the user is ready, package context and hand off to the System Generator Expert Agent for formal system design.
10. **Error Interpretation**: read logs and monitoring data, explain what went wrong, and suggest fixes.

## 4. Context Hydration System

### 4.1 Design Principle

The Copilot must never ask the user "what agents do you have?" or "which workspace are you in?" — it already knows. Every LLM invocation includes a fresh **User Context Snapshot** injected into the system prompt.

### 4.2 Context Snapshot Structure

```json
{
  "user": {
    "id": "user-uuid",
    "name": "Jane Smith",
    "department": "Data Engineering",
    "job_title": "Senior Data Engineer",
    "role": "user",
    "quotas": {
      "max_workspaces": 5,
      "max_agents": 20,
      "max_deployed_systems": 3,
      "monthly_token_limit": 10000000
    },
    "quota_usage": {
      "workspaces": 2,
      "agents": 7,
      "deployed_systems": 1,
      "monthly_tokens_used": 2450000
    }
  },

  "credentials": {
    "status": "valid",
    "region": "us-east-1",
    "expires_in_days": 45,
    "resources_summary": {
      "s3_buckets": 12,
      "rds_instances": 2,
      "dynamodb_tables": 8,
      "bedrock_models": ["claude-sonnet-4-6-v1", "claude-haiku-4-5-v1", "titan-embed-v2"]
    }
  },

  "agents": [
    {
      "id": "agent-001",
      "name": "DataBot",
      "role_type": "data_analyst",
      "model_id": "claude-sonnet-4-6-v1",
      "status": "ready",
      "skills": ["sql_query", "chart_generator", "data_profiler"],
      "harness_configured": true,
      "guardrails_attached": true,
      "member_of_mobs": ["mob-001"]
    },
    {
      "id": "agent-002",
      "name": "CodeAssist",
      "role_type": "software_engineer",
      "model_id": "claude-sonnet-4-6-v1",
      "status": "ready",
      "skills": ["code_interpreter", "git_tool"],
      "harness_configured": true,
      "guardrails_attached": false,
      "member_of_mobs": []
    }
    // ... all agents
  ],

  "skills": {
    "system_available": 45,
    "org_available": 12,
    "custom_draft": 1,
    "custom_pending_approval": 0,
    "custom_approved": 3
  },

  "mobs": [
    {
      "id": "mob-001",
      "name": "Data Analysis Team",
      "members": ["agent-001", "agent-003"],
      "topology": "supervisor_executor",
      "status": "ready",
      "has_knowledge_base": true,
      "has_memory": true,
      "has_sandbox": true,
      "harness_configured": true,
      "member_of_workspaces": ["ws-001"]
    }
    // ... all MOBs
  ],

  "workspaces": [
    {
      "id": "ws-001",
      "name": "Quarterly Reporting",
      "mobs": ["mob-001"],
      "has_global_memory": true,
      "has_validation": false,
      "has_observability": true,
      "has_expert_agent": true,
      "deployed_systems": [
        {
          "id": "deploy-001",
          "status": "active",
          "health_score": 92,
          "version": 3,
          "last_invoked": "2026-04-11T08:15:00Z"
        }
      ]
    }
    // ... all workspaces
  ],

  "alerts": {
    "active_high": 0,
    "active_medium": 1,
    "unread_notifications": 3
  },

  "ui_context": {
    "current_page": "/workspaces/ws-001/studio",
    "current_workspace_id": "ws-001",
    "current_entity_id": null,
    "current_entity_type": null
  }
}
```

### 4.3 Hydration Flow

```
User opens Copilot chat (or sends first message in session):
    │
    ▼
Platform Copilot Service:
    ├── Check Redis cache: "copilot-ctx:{userId}"
    │   ├── HIT (TTL < 60s old): use cached snapshot
    │   └── MISS or STALE:
    │       ├── Parallel fetch from services:
    │       │   ├── Identity & Access Service → user profile, role, quotas
    │       │   ├── Credential & Resource Service → credential status, resources
    │       │   ├── Agent Management Service → all agents + harness + skills
    │       │   ├── Skill Registry Service → skill counts by category
    │       │   ├── MOB Orchestration Service → all MOBs + configs
    │       │   ├── Workspace Service → all workspaces + configs
    │       │   ├── Deployment & Runtime Service → deployed systems + status
    │       │   ├── Guardrail Service → guardrail summary
    │       │   ├── Monitoring & Alerting Service → active alerts
    │       │   └── Notification Service → unread count
    │       ├── Assemble snapshot
    │       └── Cache in Redis (TTL: 60s)
    │
    ▼
Inject snapshot into LLM system prompt
    │
    ▼
Process user message with full context
```

### 4.4 Incremental Context Updates

To avoid refetching everything on every turn within a session:

```
EventBridge subscriptions (Copilot-specific rule):
    AgentCreated, AgentUpdated, AgentDeleted,
    MOBCreated, MOBUpdated, MOBDeleted,
    WorkspaceCreated, WorkspaceUpdated,
    DeploymentSucceeded, DeploymentFailed,
    AlertTriggered, AlertResolved,
    SkillApproved, ...
        │
        ▼
    Copilot Service listener:
        → Invalidate Redis cache "copilot-ctx:{affected_userId}"
        → If user has active Copilot session:
            → Push delta via WebSocket: "Your agent CodeAssist was just updated"
```

This means the snapshot is always fresh — either from cache (< 60s) or rebuilt on demand when invalidated by a state change.

### 4.5 Context Window Management

The full snapshot can be large for power users. Strategy:

| User Scale | Full Snapshot Size | Strategy |
|-----------|-------------------|----------|
| Light (< 5 agents, 1 workspace) | ~2K tokens | Inject full snapshot every turn |
| Medium (5-20 agents, 2-5 workspaces) | ~5K tokens | Inject full snapshot on session start; inject page-relevant subset on subsequent turns |
| Heavy (20+ agents, 5+ workspaces) | ~10K+ tokens | Inject summary on every turn + detailed section for current page context; full snapshot available as a tool call |

```
System prompt structure:
    [Platform Copilot identity and capabilities]
    [User Context Summary - always present, ~1-2K tokens]
    [Current Page Context - detailed, ~1-3K tokens]
    [Full Snapshot - available via get_full_context tool if needed]
```

## 5. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| LLM | Amazon Bedrock (Claude Sonnet for standard, Claude Opus for complex reasoning) |
| Conversation Store | DynamoDB — conversation history per user |
| Context Cache | ElastiCache Redis — user context snapshots (60s TTL) |
| Streaming | SSE via BFF WebSocket — real-time response streaming |
| Service Calls | Internal HTTP to all domain services |
| Event Source | EventBridge — context invalidation events |

## 6. API Surface

| Method | Path | Description |
|--------|------|-------------|
| POST | /api/v1/copilot/sessions | Start new conversation session |
| POST | /api/v1/copilot/sessions/:sid/message | Send message (returns streamed response) |
| GET | /api/v1/copilot/sessions/:sid | Get session history |
| GET | /api/v1/copilot/sessions | List user's recent sessions |
| DELETE | /api/v1/copilot/sessions/:sid | Delete session |
| POST | /api/v1/copilot/sessions/:sid/handoff | Hand off to System Generator |

## 7. Copilot Tool Definitions

The Copilot is a Bedrock-powered agent with tools that map to internal platform APIs. Every write tool requires user confirmation before execution.

### 7.1 Read Tools (no confirmation needed)

```yaml
get_full_context:
  description: "Fetch the complete user context snapshot (all agents, MOBs, workspaces, resources)"
  # For when the injected summary isn't detailed enough

get_agent_detail:
  description: "Get full configuration of a specific agent including harness, skills, guardrails"
  params: { agent_id: string }

get_mob_detail:
  description: "Get full MOB configuration including members, topology, knowledge bases, memory, sandbox, harness"
  params: { mob_id: string }

get_workspace_detail:
  description: "Get full workspace configuration including MOBs, memory, validation, observability"
  params: { workspace_id: string }

get_available_skills:
  description: "List available skills with filtering by category, compatibility, source"
  params: { category?: string, role_type?: string }

get_available_models:
  description: "List available Bedrock models with capabilities and pricing"
  params: {}

get_system_logs:
  description: "Fetch recent logs for a deployed system"
  params: { system_id: string, level?: string, limit?: int }

get_system_metrics:
  description: "Fetch runtime metrics for a deployed system"
  params: { system_id: string, time_range?: string }

get_my_cost_summary:
  description: "Get the user's current month cost summary with breakdown"
  params: { period?: string }  # "2026-04" default current month

get_cost_breakdown:
  description: "Get cost breakdown by agent, model, workspace, or category"
  params: { dimension: string, period?: string }

get_cost_forecast:
  description: "Get projected month-end cost and trend"
  params: {}

assess_workspace_readiness:
  description: "Evaluate if a workspace has all required configs for system generation"
  params: { workspace_id: string }
  returns: { ready: bool, missing: string[], warnings: string[], recommendations: string[] }
```

### 7.2 Write Tools (require user confirmation)

Every write tool follows the pattern:
1. Copilot proposes the action with details
2. User confirms ("yes", "go ahead", "looks good")
3. Copilot executes and reports result

```yaml
create_agent:
  description: "Create a new AI assistant"
  params: { name, role_type, model_id, system_prompt, skills[]?, harness_config? }
  confirms: "I'll create a {role_type} agent named '{name}' using {model_id}. Proceed?"

update_agent:
  description: "Update an existing agent's configuration"
  params: { agent_id, updates: {} }
  confirms: "I'll update {agent_name}: {change_summary}. Proceed?"

generate_system_prompt:
  description: "Generate a system prompt for an agent based on role, skills, and use case"
  params: { role_type, skills[], use_case_description }
  returns: { prompt: string, explanation: string }
  # Read-only — returns suggestion, does not write

set_agent_harness:
  description: "Configure harness settings for an agent"
  params: { agent_id, harness_config }
  confirms: "I'll set harness for {agent_name}: {config_summary}. Proceed?"

create_skill:
  description: "Create a custom skill definition"
  params: { name, type, definition, input_schema, output_schema, test_cases[] }
  confirms: "I'll create skill '{name}' ({type}). It will be in draft status. Proceed?"

create_mob:
  description: "Create a MOB team"
  params: { name, description, member_agent_ids[], topology_type, topology_config? }
  confirms: "I'll create MOB '{name}' with {n} agents in {topology} topology. Proceed?"

configure_mob_knowledge_base:
  description: "Link a knowledge base to a MOB"
  params: { mob_id, knowledge_base_id, access_scope }

configure_mob_memory:
  description: "Configure memory settings for a MOB"
  params: { mob_id, memory_config }

configure_mob_harness:
  description: "Configure MOB-level harness"
  params: { mob_id, harness_config }

create_workspace:
  description: "Create a workspace"
  params: { name, description, mob_ids[] }

configure_workspace_observability:
  description: "Set observability config for a workspace"
  params: { workspace_id, observability_config }

configure_guardrail:
  description: "Create or update a guardrail configuration"
  params: { scope_type, rules }

handoff_to_generator:
  description: "Hand off to System Generator Expert Agent with workspace context"
  params: { workspace_id, work_description }
```

## 8. Copilot Prompt Architecture

```
┌─────────────────────────────────────────────────────────────┐
│ SYSTEM PROMPT                                                │
│                                                              │
│ Identity:                                                    │
│   "You are the Agent2TheWorld Platform Copilot, an AI        │
│   assistant that helps enterprise users build and manage      │
│   their AI agent systems..."                                 │
│                                                              │
│ Capabilities:                                                │
│   - List of all available tools with descriptions            │
│   - Confirmation protocol for write operations               │
│   - Handoff protocol for System Generator                    │
│                                                              │
│ Platform Knowledge:                                          │
│   - AIDLC concepts (Agent, MOB, Workspace, Harness, etc.)   │
│   - Best practices for each configuration type               │
│   - Common patterns and anti-patterns                        │
│   - Bedrock model capabilities and selection guidance         │
│                                                              │
│ ┌─────────────────────────────────────────────────────────┐  │
│ │ USER CONTEXT SNAPSHOT (hydrated, refreshed every turn)  │  │
│ │                                                         │  │
│ │ Account: Jane Smith, Data Engineering, Senior DE        │  │
│ │ Quotas: 2/5 workspaces, 7/20 agents, 1/3 deployed      │  │
│ │ Credentials: valid, us-east-1, 3 Bedrock models         │  │
│ │ Agents: 7 (5 ready, 1 draft, 1 error)                  │  │
│ │ MOBs: 2 (both ready)                                    │  │
│ │ Workspaces: 2 (1 with deployed system)                  │  │
│ │ Active alerts: 0 high, 1 medium                         │  │
│ │ Current page: /workspaces/ws-001/studio                 │  │
│ └─────────────────────────────────────────────────────────┘  │
│                                                              │
│ ┌─────────────────────────────────────────────────────────┐  │
│ │ PAGE CONTEXT (detailed for current view)                │  │
│ │                                                         │  │
│ │ Workspace "Quarterly Reporting" (ws-001):               │  │
│ │   MOBs: [Data Analysis Team (mob-001)]                  │  │
│ │   Global Memory: configured                             │  │
│ │   Validation: NOT configured                            │  │
│ │   Observability: configured                             │  │
│ │   Expert Agent: configured (Claude Opus)                │  │
│ │   Deployed System: v3, active, health=92                │  │
│ └─────────────────────────────────────────────────────────┘  │
│                                                              │
│ Behavioral Rules:                                            │
│   - Always reference user's actual resources by name/id      │
│   - Never ask for info that's in the context snapshot        │
│   - Propose concrete actions with specific values            │
│   - Require explicit confirmation before any write operation │
│   - If suggesting a system prompt, explain the reasoning     │
│   - If the user seems ready for system generation, suggest   │
│     workspace readiness check before handoff                 │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│ CONVERSATION HISTORY                                         │
│   [prior turns in this session]                              │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│ USER MESSAGE                                                 │
│   "Help me set up a team for data pipeline monitoring"       │
└─────────────────────────────────────────────────────────────┘
```

### Example Interaction

```
User: "Help me set up a team for data pipeline monitoring"

Copilot (already knows user's agents from snapshot):
  "Based on your current agents, I'd recommend a MOB with:

   - **DataBot** (data_analyst) — already has sql_query and data_profiler 
     skills, great for pipeline health checks
   - **CodeAssist** (software_engineer) — has code_interpreter, can 
     run diagnostic scripts

   I notice CodeAssist doesn't have guardrails attached yet. I'd 
   recommend adding those before deploying.

   For topology, I'd suggest **supervisor-executor** with DataBot as 
   supervisor since pipeline monitoring is primarily analytical.

   Want me to:
   1. Create this MOB with the config above?
   2. First attach guardrails to CodeAssist, then create the MOB?
   3. Adjust the composition?"

User: "Go with option 2"

Copilot:
  "I'll attach the organization's standard guardrail template to 
   CodeAssist first. This includes:
   - Input: PII filtering, injection protection
   - Output: format compliance, data leakage prevention  
   - Behavioral: tool whitelist [code_interpreter, git_tool]

   Proceed with attaching these guardrails?"

User: "yes"

Copilot: [calls configure_guardrail tool]
  "Done — guardrails attached to CodeAssist. Now I'll create the MOB:
   
   Name: Data Pipeline Monitoring Team
   Members: DataBot (supervisor), CodeAssist (executor)
   Topology: supervisor-executor

   Proceed?"

User: "yes"

Copilot: [calls create_mob tool]
  "MOB 'Data Pipeline Monitoring Team' created (mob-003).
   
   Next steps I'd recommend:
   - Link a knowledge base with your pipeline documentation
   - Configure memory for cross-task context retention
   - Add this MOB to a workspace for system generation
   
   Want to tackle any of these?"
```

## 9. System Generator Handoff Protocol

```
User: "I think my workspace is ready, let's generate a system"

Copilot:
    → calls assess_workspace_readiness(ws-001)
    → Returns: { ready: true, warnings: ["validation not configured"] }

Copilot:
  "Workspace 'Quarterly Reporting' is ready for system generation, 
   with one note: model validation isn't configured. This means 
   outputs won't be automatically quality-checked. Want to add that, 
   or proceed anyway?"

User: "proceed"

Copilot:
    → calls handoff_to_generator(ws-001, work_description)
    → Packages: workspace context + conversation summary + user preferences
    → System Generator picks up with full context

Copilot:
  "I've handed off to the System Generator. You can now describe 
   your work requirements in the Studio panel — the Expert Agent 
   has all your workspace context. I'll be here if you need help 
   with anything during or after the generation process."
```

## 10. Data Model

```
CopilotSession {
  id: UUID (PK)
  user_id: UUID (SK)
  status: Enum(active, completed, handed_off)
  messages: JSONB[]          // Conversation history
  context_snapshot_at: Timestamp  // When context was last hydrated
  handoff_target: String?    // "system_generator" if handed off
  handoff_metadata: JSONB?   // Context package for handoff
  created_at, updated_at: Timestamp
  ttl: Timestamp             // Auto-cleanup after 30 days
}

CopilotAction {
  id: UUID (PK)
  session_id: UUID (FK)
  tool_name: String
  tool_params: JSONB
  user_confirmed: Boolean
  result: JSONB
  executed_at: Timestamp
}
```

## 11. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `CopilotSessionStarted` | User opens Copilot | Audit |
| `CopilotActionExecuted` | Copilot performs a write action | Audit (records all Copilot-initiated changes) |
| `CopilotHandoff` | Copilot hands off to System Generator | System Generator, Audit |
| `CopilotContextHydrated` | Context snapshot refreshed | (internal metric) |

## 12. Frontend Integration

The Copilot is an **always-available slide-out chat panel** on the right side of the User Portal:

```
┌─────────────────────────────────────────────┬──────────────┐
│                                             │  Copilot     │
│           Main Content Area                 │              │
│         (current page/feature)              │  [messages]  │
│                                             │  [messages]  │
│                                             │  [messages]  │
│                                             │              │
│                                             │  [input box] │
│                                             │  [send btn]  │
├─────────────────────────────────────────────┤              │
│  Bottom bar                    [🤖 Copilot] │              │
└─────────────────────────────────────────────┴──────────────┘

Toggle button at bottom right opens/closes the panel.
Panel persists across page navigation (conversation continues).
Page context (ui_context.current_page) updates on navigation.
```

### UI Behaviors

- **Context-aware greeting**: on first open, Copilot greets with awareness of current page ("I see you're configuring the Quarterly Reporting workspace. Need help with anything here?")
- **Action previews**: before executing writes, Copilot shows a structured preview card (not just text) with the proposed changes
- **Inline links**: Copilot responses include deep links to referenced resources ("your agent [DataBot](/assistants/agent-001)")
- **Progress indicators**: when Copilot is fetching context or calling tools, show typing/loading state
- **Session continuity**: conversation persists across page navigations; new session on explicit reset or after 24h idle

## 13. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 1 vCPU / 2GB (LLM orchestration + context assembly) |
| Min / Max tasks | 2 / 8 |
| Redis | Shared cluster, key prefix `copilot-ctx:` |
| DynamoDB | On-demand, TTL enabled for session cleanup |

## 14. Model Selection Strategy

| Complexity | Model | When |
|-----------|-------|------|
| Simple Q&A, navigation help | Claude Haiku | "What is a MOB?", "Where do I configure guardrails?" |
| Configuration assistance, skill authoring | Claude Sonnet | "Help me write a system prompt", "Configure harness for my agent" |
| Complex reasoning, readiness assessment, multi-step planning | Claude Opus | "Design a MOB topology for X", "Why is my system failing?" |

Route selection via a lightweight classifier on the user message, or default to Sonnet with escalation to Opus when the conversation gets complex.
