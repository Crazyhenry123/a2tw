# 01 — Overview

## What A2TW is

Agent2TheWorld (A2TW) is an **enterprise AI-agent production platform** that sits on top of Amazon Bedrock and Bedrock AgentCore. It lets organizations:

1. **Compose** multi-agent AI systems visually (users pick agents, skills, MOBs, knowledge bases, data sources, guardrails).
2. **Validate** those systems through an eval gate — safety probes, config checks, package verification, LLM-based repair.
3. **Deploy** them as isolated AgentCore runtimes (microVMs) with Cedar-policy-gated tool calls.
4. **Operate** them with per-session token budgets, composite health scoring, and append-only audit trails.
5. **Govern** them through a 3-layer admin hierarchy (global admin → dept admin → user).

The target customer is an enterprise that wants the ergonomics of an AI-assistant builder but cannot accept the blast radius of a shadow-IT LLM platform: uncontrolled tool access, no audit, unbounded cost, no data-boundary guarantees, no skill approval workflow.

## Who this is for

| Audience | What they do in A2TW |
|----------|----------------------|
| **Global admin** (Platform Ops, CISO, Legal) | Publishes mandatory guardrails, curates the global resource catalog, manages roles & quota templates, approves cross-dept skills. |
| **Department admin** (Team lead, Eng manager) | Selects resources from the catalog for their department, authors knowledge bases and tools (Tool Studio), approves skills, reviews deployment packages, runs Playground tests. |
| **User** (IC engineer, analyst) | Chats with the Expert Agent to design a system, reviews and confirms the proposal, signs the deployment package, watches the deploy SSE feed, monitors running agents. |
| **Readonly user** (Auditor, Compliance) | Views everything in their scope but cannot mutate. |

A working engineer on the team probably wears several hats — you will be the dept admin *and* a user *and* an operator of the platform itself.

## The two-plane model

A2TW deliberately splits the world into a **control plane** and a **data plane**. Every surprise in the codebase traces back to this split, so it is worth over-explaining:

```
┌──────────────────────────────────────────────────────────────┐
│  CONTROL PLANE — we own the code                             │
│  8 FastAPI services on ECS Fargate + React SPAs on S3/CF     │
│  PostgreSQL (schema-per-service) + Redis + DynamoDB          │
│  This is what every user request hits first.                 │
└──────────────────────────────────────────────────────────────┘
                            │
                 deploys & invokes
                            ▼
┌──────────────────────────────────────────────────────────────┐
│  DATA PLANE — AWS owns the runtime, we own the artifacts     │
│  Amazon Bedrock AgentCore: Runtime, Gateway, Policy (Cedar), │
│  Memory, Identity, Registry, Evaluations                     │
│  Deployed agents execute here in isolated microVMs.          │
│  Tool calls go through an AgentCore Gateway per department.  │
└──────────────────────────────────────────────────────────────┘
```

**Control plane responsibilities** — authz, RBAC, quota, resource discovery, proposal building, package signing, eval gate, audit. These are ordinary web-service concerns and can be unit-tested locally.

**Data plane responsibilities** — LLM inference, tool execution, policy enforcement at runtime, session memory. These require real AWS and cost real money; we wrap them behind 9 client classes under `packages/a2tw_common/clients/aws/`.

Practical consequence: *almost nothing* in the control plane directly calls an LLM. The System Generator service does (for the Expert Agent itself), but every deployed *customer* agent runs in AgentCore, not in our ECS tasks.

## Key concepts (glossary)

| Term | Definition |
|------|------------|
| **Agent** | A single-role AI definition (system prompt, LLM binding, skill bindings, tool bindings, guardrail bindings). |
| **Skill** | A reusable prompt fragment / capability unit sourced from the Anthropic SKILL.md convention. Has versions + approval. |
| **MOB** (Multi-Agent Organization Block) | A team of agents with a topology (serial pipeline, parallel, supervisor-executor, custom). |
| **Workspace** | A container that binds MOBs, knowledge bases, data sources, and AWS credentials into one deployable unit. |
| **Proposal** | An Expert-Agent-authored plan for a workspace: system architecture, orchestration, resource estimate. User confirms it before deploy. |
| **Deployment Package** | A frozen, signed, versioned bundle built from a confirmed proposal. Must pass verification (sandboxed probes) before deploy. |
| **Guardrail** | A content-filter config. Has local regex rules + a Bedrock Guardrail mapping for semantic checks. |
| **Data Source** | A reusable binding to a leaf AWS resource (an S3 prefix, a DynamoDB table, a KB, a DB, an index). |
| **Dept MCP Gateway** | One AgentCore Gateway per department, pre-registered with that dept's approved tools and MCP servers. Each invocation passes per-user identity. |
| **Harness** | Cross-cutting layer (schema `harness`) that tracks eval runs, tool-call decisions, session budgets, agent checkpoints. |

## Phase history

A2TW is built iteratively in phases. The dev_journal (`dev_journal/README.md`) has 14 session files spanning all phases. Summary:

| Phase | Dates | What shipped |
|-------|-------|--------------|
| **0 — Preflight** | 2026-04-11 | 70 user stories across 15 epics, 9 microservices (later consolidated to 8), 9 OpenAPI specs, schema-per-service decision, principal architect review. |
| **1 — Core MVP** | 2026-04-11 → 04-13 | 8 production services, shared packages (a2tw_dal, a2tw_common), RBAC 10-phase hardening (154 tests), Expert Agent with SSE streaming, Bedrock guardrails (5 policy types), 13 resource scanners, Data Sources, MCP Registry (73+), Skill Registry (17 SKILL.md). |
| **2 — Orchestrator + real AgentCore** | 2026-04-14 → 04-16 | 8-step AgentCore deployment pipeline, Expert Agent resource tools, deployment events + SSE + per-step retry, Agent Context sidebar, real resource discovery from 5 AWS services. |
| **3 — Dept-admin workstation** | 2026-04-21 → 04-23 | Bedrock KB authoring UI (4 vector-store options), Tool Studio (Monaco editor + coding agent), CodeBuild-per-tool Lambda deploy, Playground invoke, per-department MCP gateway topology, live DB bootstrap (migrations 001–022). |
| **4 — Tiered catalog + verification gate** | 2026-04-24 | Tiered MCP (320) + Skill (374) catalog ingestion, Redis two-tier cache, YAML pins, promotion counter, query-param auth fallback for SSE. |
| **5 — Package verification + escalation** | 2026-04-27 | Sandboxed Code Interpreter verifier (6 probes), sign gate gated on verification, verify-failure recovery UX, repair-agent verifier mode (5-iteration cap), package escalation inbox, stub-module preamble (`a2tw_runtime` + strands shims), migration 027. |

Current state as of **2026-04-28** is post-Phase-5, with deployment packages as the canonical deploy artifact, repair agent in the loop, and the dept-admin workstation fully wired end-to-end.

## Where to go next

- If you want to understand *how the services fit together*, read [02-architecture.md](02-architecture.md).
- If you want to understand *the database*, read [03-data-model.md](03-data-model.md).
- If you want to understand *what happens when someone uses the platform*, read [04-request-lifecycle.md](04-request-lifecycle.md).
- If you want to *deploy something*, read [05-deployment-and-ops.md](05-deployment-and-ops.md).
- If you want the *how-does-X-actually-work* detail, pick a feature from [features/README.md](features/README.md).
