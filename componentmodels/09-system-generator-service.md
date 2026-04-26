# Component Model: System Generator Service

## 1. Overview

The brain of the platform — hosts the Expert Agent that analyzes Workspace resources and generates optimal multi-agent (or workflow) system designs. This is the most compute-intensive service, orchestrating LLM interactions to produce deployable AI system specifications.

## 2. Mapped User Stories

- **EP-06**: US-0601 (configure expert Agent), US-0602 (generate system proposal), US-0603 (preview/confirm), US-0604 (build), US-0605 (iterate)

## 3. Responsibilities

1. **Expert Agent Configuration**: manage per-Workspace expert Agent settings (model, prompt, resource scope).
2. **Resource Analysis**: fetch and comprehend all Workspace resources (MOBs, Agents, Skills, knowledge bases).
3. **System Design Generation**: invoke LLM to produce architecture proposals with topology, orchestration, and resource estimates.
4. **Multi-turn Refinement**: maintain conversation state for iterative proposal improvement.
5. **Proposal Management**: store, version, lock, and export system proposals.
6. **Build Orchestration**: transform confirmed proposals into deployable configurations and hand off to Deployment Service.

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| LLM Integration | Amazon Bedrock (boto3, Converse API) |
| Database | Aurora PostgreSQL — proposals, expert Agent configs |
| Object Storage | S3 — exported specs (JSON/YAML), conversation history |
| Streaming | SSE via BFF WebSocket — generation progress |
| Task Queue | SQS — async build orchestration |

## 5. API Surface

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/workspaces/:wid/expert-agent | Get expert Agent config | US-0601 |
| PUT | /api/v1/workspaces/:wid/expert-agent | Configure expert Agent | US-0601 |
| POST | /api/v1/generator/sessions | Start generation session (chat) | US-0602 |
| POST | /api/v1/generator/sessions/:sid/message | Send message (multi-turn) | US-0602 |
| GET | /api/v1/generator/sessions/:sid | Get session state + progress | US-0602 |
| GET | /api/v1/generator/proposals/:id | Get proposal detail | US-0603 |
| PATCH | /api/v1/generator/proposals/:id | Fine-tune proposal (manual edits) | US-0603 |
| POST | /api/v1/generator/proposals/:id/confirm | Lock and confirm proposal | US-0603 |
| POST | /api/v1/generator/proposals/:id/export | Export as JSON/YAML | US-0602 |
| POST | /api/v1/generator/proposals/:id/build | Trigger build pipeline | US-0604 |
| POST | /api/v1/generator/proposals/:id/iterate | Create new version from existing | US-0605 |

## 6. System Generation Pipeline

```
1. USER INPUT
   User describes work requirements (chat or structured form)
        │
2. RESOURCE ANALYSIS
   Expert Agent fetches Workspace resources:
   ├── Workspace Service → MOB list, global Memory config
   ├── MOB Orchestration Service → Agent members, topologies, skills, harness
   ├── Knowledge Base Service → available KBs
   ├── Guardrail Service → available guardrails
   └── Credential & Resource Service → available AWS resources
        │
3. LLM GENERATION (streaming)
   Expert Agent (Bedrock, Claude Opus/Sonnet) produces:
   ├── System type recommendation + rationale
   ├── Architecture topology (directed graph JSON)
   ├── MOB orchestration plan
   └── Resource requirements estimate
        │  ↓ stream progress via EventBridge → BFF → WebSocket
        │
4. PROPOSAL STORAGE
   Proposal saved as versioned document in Aurora + S3
        │
5. MULTI-TURN REFINEMENT (optional)
   User provides feedback → Expert Agent iterates
        │
6. CONFIRMATION & BUILD
   User confirms → proposal locked → BuildRequested event
   Deployment & Runtime Service takes over
```

## 7. Data Model

```
ExpertAgentConfig {
  workspace_id: UUID (PK, FK → Workspace)
  model_id: String          // Bedrock model ID
  system_prompt: Text
  resource_scope: JSONB     // { mob_ids: [], kb_ids: [], tool_scopes: [] }
  temperature: Float
  max_tokens: Int
}

GenerationSession {
  id: UUID (PK)
  workspace_id: UUID (FK → Workspace)
  user_id: UUID (FK → User)
  status: Enum(active, completed, abandoned)
  messages: JSONB[]         // Conversation history
  proposal_id: UUID? (FK → SystemProposal)
  created_at, updated_at: Timestamp
}

SystemProposal {
  id: UUID (PK)
  workspace_id: UUID (FK → Workspace)
  session_id: UUID (FK → GenerationSession)
  version: Int
  parent_version_id: UUID?  // For iterations
  system_type: Enum(multi_agent, workflow, hybrid)
  architecture: JSONB       // Topology graph: nodes, edges, groups
  orchestration_plan: JSONB // MOB assignments, I/O definitions per stage
  resource_estimate: JSONB  // { tokens, execution_time, tools, cost }
  status: Enum(draft, confirmed, building, deployed, failed)
  spec_s3_key: String?      // Exported JSON/YAML
  created_at, confirmed_at: Timestamp
}
```

## 8. Expert Agent Prompt Architecture

```
SYSTEM PROMPT (configurable):
  "You are an AI system architect for enterprise deployment..."
  + Platform capabilities description
  + Available resource catalog (injected at runtime)
  + Output format specification (structured JSON for topology)

CONTEXT INJECTION:
  + Workspace resource summary (MOBs, Agents, Skills, KBs)
  + Constraints (quotas, guardrails, compliance requirements)

USER MESSAGE:
  + Work description
  + (Iteration feedback if multi-turn)

OUTPUT FORMAT:
  {
    "system_type": "multi_agent",
    "rationale": "...",
    "topology": { "nodes": [...], "edges": [...] },
    "orchestration": { "stages": [...] },
    "resource_estimate": { ... }
  }
```

## 9. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `GenerationStarted` | Session created | BFF (progress), Audit |
| `GenerationProgress` | LLM streaming chunks | BFF (animation phases) |
| `ProposalReady` | LLM completed proposal | BFF (notify), Audit |
| `ProposalConfirmed` | User confirms | Audit |
| `BuildRequested` | User triggers build | Deployment & Runtime Service |

## 10. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 1 vCPU / 4GB (LLM orchestration is memory-heavy) |
| Min / Max tasks | 2 / 10 (scales with generation load) |
| Timeout | Long-running: up to 5 minutes per LLM call |
