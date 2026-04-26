# High-Level System Architecture Overview

## 1. System Name

**Agent2TheWorld** — An AI Agent Production Platform built on the Amazon AIDLC paradigm.

## 2. Architectural Vision

Enable enterprise users to visually compose, validate, deploy, and operate production-grade multi-agent AI systems through a self-service platform, with full lifecycle governance from creation to retirement.

## 3. Architectural Style

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Decomposition | Domain-driven Microservices | Each bounded context owns its data and scales independently |
| Communication (sync) | REST + gRPC | REST for public APIs, gRPC for internal high-throughput service-to-service |
| Communication (async) | Event-driven via Amazon EventBridge | Decouples long-running workflows (build, deploy, scan) from request paths |
| Frontend | React SPA + WebSocket | Rich interactive UI with real-time updates for monitoring and animation |
| Deployment | Containers on AWS ECS Fargate | Serverless containers — no cluster management, auto-scaling |
| Data | Polyglot persistence | PostgreSQL (relational), DynamoDB (high-throughput metadata), ElastiCache Redis (cache/session), S3 (objects) |
| Security | Zero-trust, defense in depth | mTLS between services, KMS envelope encryption, Cognito + IAM Identity Center for authn |
| Agent-to-Tool Plane | AgentCore managed stack | Gateway (MCP proxy), Identity (workload creds), Policy (Cedar authz), Registry (tool discovery) |

## 4. Layered Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                     PRESENTATION LAYER                              │
│  ┌──────────────────────┐  ┌──────────────────────────────────┐     │
│  │  Web Application     │  │  Admin Portal                    │     │
│  │  (React + Vite)      │  │  (React + Vite)                  │     │
│  └──────────┬───────────┘  └──────────────┬───────────────────┘     │
│             │          CloudFront CDN      │                        │
├─────────────┼─────────────────────────────┼────────────────────────┤
│             ▼         EDGE LAYER          ▼                        │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │              API Gateway (Amazon API Gateway)                │   │
│  │         Rate Limiting · Auth · Request Routing               │   │
│  └──────────────────────────┬──────────────────────────────────┘   │
│                             ▼                                      │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │                  BFF Service (optional)                      │   │
│  │       Aggregation · WebSocket Hub · SSE Streaming            │   │
│  └──────────────────────────┬──────────────────────────────────┘   │
├──────────────────────────────┼─────────────────────────────────────┤
│                    CORE DOMAIN SERVICES                             │
│                              │                                     │
│  ┌────────────┐ ┌────────────┐ ┌──────────────┐ ┌──────────────┐  │
│  │ Identity & │ │ Credential │ │    Agent      │ │    Skill     │  │
│  │  Access    │ │  & Resource│ │  Management   │ │   Registry   │  │
│  │  Service   │ │  Service   │ │   Service     │ │   Service    │  │
│  └────────────┘ └────────────┘ └──────────────┘ └──────────────┘  │
│                                                                    │
│  ┌────────────┐ ┌────────────┐ ┌──────────────┐ ┌──────────────┐  │
│  │    MOB     │ │ Workspace  │ │   System     │ │  Deployment  │  │
│  │Orchestration│ │  Service   │ │  Generator   │ │  & Runtime   │  │
│  │  Service   │ │            │ │   Service    │ │   Service    │  │
│  └────────────┘ └────────────┘ └──────────────┘ └──────────────┘  │
│                                                                    │
│  ┌────────────┐ ┌────────────┐ ┌──────────────┐                    │
│  │ Guardrail  │ │ Knowledge  │ │  Platform    │                    │
│  │  Service   │ │   Base     │ │  Copilot     │                    │
│  │            │ │  Service   │ │  Service     │                    │
│  └────────────┘ └────────────┘ └──────────────┘                    │
├───────────────────────────────────────────────────────────────────┤
│              AGENTCORE MANAGED LAYER (Agent-to-Tool Plane)         │
│                                                                    │
│  ┌────────────┐ ┌────────────┐ ┌──────────────┐ ┌──────────────┐  │
│  │ AgentCore  │ │ AgentCore  │ │  AgentCore   │ │  AgentCore   │  │
│  │ Identity   │ │  Gateway   │ │   Policy     │ │  Registry    │  │
│  │            │ │  (MCP)     │ │  (Cedar)     │ │              │  │
│  │ Workload ID│ │ Tool proxy │ │ Fine-grained │ │ Tool catalog │  │
│  │ Token Vault│ │ Cred inject│ │ default-deny │ │ MCP servers  │  │
│  │ OAuth flows│ │ Semantic   │ │ per-call eval│ │ Governance   │  │
│  │ Delegation │ │ search     │ │              │ │ Approval     │  │
│  └────────────┘ └────────────┘ └──────────────┘ └──────────────┘  │
├───────────────────────────────────────────────────────────────────┤
│                   PLATFORM SERVICES                                │
│                                                                    │
│  ┌────────────┐ ┌────────────┐ ┌──────────────┐ ┌──────────────┐  │
│  │ Monitoring │ │  Logging   │ │ Notification │ │    Admin &   │  │
│  │ & Alerting │ │ & Tracing  │ │   Service    │ │  Governance  │  │
│  │  Service   │ │  Service   │ │              │ │   Service    │  │
│  └────────────┘ └────────────┘ └──────────────┘ └──────────────┘  │
│                                                                    │
│  ┌──────────────────────────────────────────┐                      │
│  │   Centralized Audit Platform            │                      │
│  │   Kinesis Firehose · S3 Data Lake ·     │                      │
│  │   OpenSearch · Athena · Anomaly Det.    │                      │
│  └──────────────────────────────────────────┘                      │
│  ┌──────────────────────────────────────────┐                      │
│  │   Cost Intelligence & Metering           │                      │
│  │   Kinesis · DynamoDB counters ·          │                      │
│  │   S3 records · Budget engine             │                      │
│  └──────────────────────────────────────────┘                      │
├───────────────────────────────────────────────────────────────────┤
│                   INFRASTRUCTURE LAYER                              │
│                                                                    │
│  EventBridge · SQS · SNS · S3 · RDS Aurora · DynamoDB ·           │
│  ElastiCache · KMS · Secrets Manager · CloudWatch · X-Ray ·       │
│  Cognito · IAM Identity Center · ECR · ECS Fargate · VPC ·        │
│  CloudFront · Route 53 · ACM · WAF                                │
└───────────────────────────────────────────────────────────────────┘
```

## 5. Bounded Contexts and Service Mapping

| Bounded Context | Service(s) | Primary Epics | Data Store |
|----------------|-----------|---------------|------------|
| Identity & Access | Identity & Access Service | EP-01, EP-11 | Aurora PostgreSQL |
| Credential Management | Credential & Resource Service | EP-02 | DynamoDB + Secrets Manager |
| Agent Lifecycle | Agent Management Service | EP-03 | Aurora PostgreSQL |
| Skill Ecosystem | Skill Registry Service | EP-03, EP-12 | Aurora PostgreSQL + S3 |
| Team Orchestration | MOB Orchestration Service | EP-04 | Aurora PostgreSQL |
| Workspace | Workspace Service | EP-05 | Aurora PostgreSQL + DynamoDB |
| System Generation | System Generator Service | EP-06 | Aurora PostgreSQL + S3 |
| Deployment & Runtime | Deployment & Runtime Service | EP-06 | DynamoDB + S3 |
| Safety | Guardrail Service | EP-07 | Aurora PostgreSQL |
| Knowledge | Knowledge Base Service | EP-04, EP-12 | S3 + Bedrock KB |
| Observability | Monitoring & Alerting Service | EP-09 | CloudWatch + DynamoDB |
| Logging | Logging & Tracing Service | EP-10 | CloudWatch Logs + OpenSearch |
| Notification | Notification Service | Cross-cutting | DynamoDB + SES |
| Governance | Admin & Governance Service | EP-13, EP-14, EP-15 | Aurora PostgreSQL |
| Audit | Audit Service | Cross-cutting | DynamoDB (append-only) |

## 6. Key Architectural Decisions

### ADR-001: Microservices over Monolith
The system has 15 distinct epics spanning identity, AI orchestration, deployment, governance, and observability. A microservices architecture enables independent team ownership, independent scaling (the System Generator and Deployment services are compute-heavy while RBAC is lightweight), and technology flexibility.

### ADR-002: Event-Driven Workflows for Long-Running Operations
AI system generation (EP-06), deployment to AgentCore, security scanning (EP-15), and resource discovery (EP-02) are inherently asynchronous. Using EventBridge as a central event bus decouples producers from consumers, enables retry/dead-letter patterns, and makes adding new consumers (e.g., audit logging) trivial.

### ADR-003: Polyglot Persistence
- **Aurora PostgreSQL**: relational data with strong consistency (RBAC, agent configs, workspace definitions)
- **DynamoDB**: high-throughput append workloads (audit logs, credential metadata, runtime metrics)
- **ElastiCache Redis**: session cache, rate-limiting counters, real-time dashboard data
- **S3**: skill artifacts, knowledge base documents, system specification files, log archives
- **OpenSearch**: full-text search over logs and audit trails

### ADR-004: Amazon Bedrock as the AI Backbone
All LLM interactions — Agent execution, Expert Agent system generation, guardrail evaluation, output validation — route through Amazon Bedrock. This provides managed model access, built-in Guardrails integration, native Knowledge Base support, and pay-per-token economics.

### ADR-005: AgentCore as the Agent-to-Tool Managed Stack
AgentCore provides four managed services — Identity, Gateway, Policy, Registry — that collectively handle agent identity, tool access, authorization, and discovery at runtime. Our platform is the **control plane** (users configure agents, tools, policies); AgentCore is the **data plane** (agents execute tool invocations). This eliminates custom MCP hosting, custom OAuth flow code, and custom tool authorization engines.

- **AgentCore Identity**: Workload Identities per agent, Token Vault for tool credentials, zero-trust delegation.
- **AgentCore Gateway**: Centralized MCP proxy (one per Workspace), tool routing, credential injection, semantic tool search.
- **AgentCore Policy**: Cedar-based default-deny policies for fine-grained tool authorization (replaces custom behavioral guardrails at the tool level).
- **AgentCore Registry**: Centralized tool/agent catalog for runtime discovery; our Skill Registry syncs approved tools here.

### ADR-006: Two-Plane Architecture (User-to-Platform vs. Agent-to-Tool)
Users interact with our API Gateway + Domain Services (Cognito JWT + RBAC). Running agents interact with AgentCore Gateway + Policy + Identity (Workload Tokens + Cedar). This clean separation means our services never handle runtime tool invocations — AgentCore does.

### ADR-007: Separation of User Portal and Admin Portal
Two distinct frontend applications share a component library but have separate routing, navigation, and auth contexts. This enforces the principle of least privilege at the UI layer and allows independent release cycles.

## 7. Cross-Cutting Concerns

| Concern | Strategy |
|---------|----------|
| **User Authentication** | Amazon Cognito (user pools) + IAM Identity Center (enterprise SSO/SAML/OIDC) |
| **User Authorization** | RBAC enforced at API Gateway + per-service policy engine |
| **Agent Authentication** | AgentCore Identity — Workload Tokens per agent |
| **Agent Tool Authorization** | AgentCore Policy — Cedar policies (default-deny, per-tool, per-agent) |
| **Encryption at rest** | KMS-managed keys; all data stores encrypted |
| **Encryption in transit** | TLS 1.3 everywhere; mTLS between services within VPC |
| **Secrets** | AWS Secrets Manager for user AWS credentials; AgentCore Identity Token Vault for tool credentials |
| **Observability** | CloudWatch metrics + X-Ray tracing + structured JSON logging |
| **Rate limiting** | API Gateway throttling + per-user token budgets in Redis |
| **CI/CD** | CodePipeline → CodeBuild → ECR → ECS blue/green deploy |
| **IaC** | AWS CDK (TypeScript) for all infrastructure |

## 8. Request Flow Examples

### 8.1 User Creates an Agent (Synchronous)
```
Browser → CloudFront → API Gateway → Identity Service (auth)
    → Agent Management Service (create)
        → Skill Registry Service (validate skills)
        → Guardrail Service (attach default guardrails)
        → AgentCore Identity (create Workload Identity for agent)
        → Aurora PostgreSQL (persist)
    → EventBridge (AgentCreated event)
        → Audit Service (log)
        → Notification Service (confirm)
    ← 201 Created
```

### 8.2 Expert Agent Generates AI System (Async Workflow)
```
Browser → API Gateway → System Generator Service (initiate)
    → EventBridge (SystemGenerationRequested)
    ← 202 Accepted + generation ID

System Generator Service:
    → Workspace Service (fetch resources)
    → MOB Orchestration Service (fetch MOB configs)
    → Bedrock (Expert Agent LLM invocation)
    → EventBridge (SystemProposalReady)
        → BFF WebSocket Hub → Browser (real-time progress)

User confirms → Deployment & Runtime Service:
    → Configure AgentCore Identity (Workload IDs, Token Vault creds)
    → Configure AgentCore Gateway (create per-Workspace, register tool targets)
    → Configure AgentCore Policy (translate guardrails → Cedar policies)
    → Publish to AgentCore Registry (agents + tools)
    → Deploy to AgentCore Runtime
    → EventBridge (SystemDeployed)
        → Monitoring Service (start tracking + Gateway metrics)
        → Notification Service (notify user)
```

### 8.3 Running Agent Invokes a Tool (Runtime — AgentCore Data Plane)
```
Agent (on AgentCore Runtime) needs to call a tool:
    → AgentCore Identity issues Workload Token (scoped to agent)
    → Agent presents token to AgentCore Gateway
    → Gateway validates token via Identity
    → AgentCore Policy evaluates Cedar policies:
        ├── Org mandatory policies
        ├── Workspace-level policies
        ├── MOB-level policies
        └── Agent-level policies
    → PERMIT: Gateway injects target credentials from Token Vault
        → Gateway routes MCP request to tool target (Lambda / MCP server / OpenAPI)
        → Response returned to agent
    → DENY: Gateway returns authorization error
        → Policy decision logged to CloudWatch → our Audit Service
```

## 9. Service Inventory

| # | Service | Type | Scaling Profile | Launch Group |
|---|---------|------|----------------|--------------|
| 1 | Identity & Access | Core Domain | Low — auth is cached | 2. Identity & Access (standalone) |
| 2 | Credential & Resource | Core Domain | Bursty — resource scans are heavy | 3. Credential & Resource (standalone) |
| 3 | Agent Management | Core Domain | Medium — steady CRUD | 4. Core Domain (merged) |
| 4 | Skill Registry | Core Domain | Low-Medium | 4. Core Domain (merged) |
| 5 | MOB Orchestration | Core Domain | Medium | 4. Core Domain (merged) |
| 6 | Workspace | Core Domain | Medium | 4. Core Domain (merged) |
| 7 | System Generator | Core Domain | High CPU/memory — LLM orchestration | 5. System Generator (standalone) |
| 8 | Deployment & Runtime | Core Domain | Bursty — deploy pipelines | 6. Deployment & Runtime (standalone) |
| 9 | Guardrail | Core Domain | Low-Medium — content guardrails only; tool-level authz offloaded to AgentCore Policy | 7. Guardrail (standalone) |
| 10 | Knowledge Base | Core Domain | Medium — indexing is async | Deferred to Phase 2 |
| 11 | Platform Copilot | Core Domain | Medium — LLM calls + context hydration from all services | Deferred to Phase 2 |
| 12 | Monitoring & Alerting | Platform | High throughput — metric ingestion | 8. Observability (merged) |
| 13 | Logging & Tracing | Platform | High throughput — log ingestion | 8. Observability (merged) |
| 14 | Notification | Platform | Bursty | 8. Observability (merged) |
| 15 | Admin & Governance | Platform | Low | 9. Audit & Governance (merged) |
| 16 | Centralized Audit Platform | Platform | High throughput — ingests from 6 event sources; anomaly detection, compliance mapping | 9. Audit & Governance (merged) |
| 17 | Cost Intelligence & Metering | Platform | Token-level metering, cost attribution (user/dept/org), budgets, forecasting | Deferred to Phase 2 |

## 10. Component Model Index

Detailed component models for each service are in this directory:

| File | Component |
|------|-----------|
| [01-frontend-web-application.md](01-frontend-web-application.md) | User Portal + Admin Portal |
| [02-api-gateway-and-bff.md](02-api-gateway-and-bff.md) | API Gateway + BFF |
| [03-identity-and-access-service.md](03-identity-and-access-service.md) | Identity & Access Service |
| [04-credential-and-resource-service.md](04-credential-and-resource-service.md) | Credential & Resource Service |
| [05-agent-management-service.md](05-agent-management-service.md) | Agent Management Service |
| [06-skill-registry-service.md](06-skill-registry-service.md) | Skill Registry Service |
| [07-mob-orchestration-service.md](07-mob-orchestration-service.md) | MOB Orchestration Service |
| [08-workspace-service.md](08-workspace-service.md) | Workspace Service |
| [09-system-generator-service.md](09-system-generator-service.md) | System Generator Service |
| [10-deployment-and-runtime-service.md](10-deployment-and-runtime-service.md) | Deployment & Runtime Service |
| [11-guardrail-service.md](11-guardrail-service.md) | Guardrail Service |
| [12-knowledge-base-service.md](12-knowledge-base-service.md) | Knowledge Base Service |
| [13-monitoring-and-alerting-service.md](13-monitoring-and-alerting-service.md) | Monitoring & Alerting Service |
| [14-logging-and-tracing-service.md](14-logging-and-tracing-service.md) | Logging & Tracing Service |
| [15-notification-service.md](15-notification-service.md) | Notification Service |
| [16-admin-and-governance-service.md](16-admin-and-governance-service.md) | Admin & Governance Service |
| [17-audit-service.md](17-audit-service.md) | Centralized Audit Platform |
| [18-data-model.md](18-data-model.md) | Data Model Overview |
| [19-infrastructure-and-deployment.md](19-infrastructure-and-deployment.md) | Infrastructure & CI/CD |
| [20-event-bus-and-integration.md](20-event-bus-and-integration.md) | Event Bus & Integration Patterns |
| [21-agentcore-integration-layer.md](21-agentcore-integration-layer.md) | AgentCore Integration (Gateway, Identity, Policy, Registry) |
| [22-platform-copilot-service.md](22-platform-copilot-service.md) | Platform Copilot Service |
| [23-cost-intelligence-service.md](23-cost-intelligence-service.md) | Cost Intelligence & Metering Service |

## 11. Launch Consolidation Strategy

At launch, consolidate from 18 services down to 9 deployed services to reduce operational overhead, infrastructure cost, and deployment complexity. Services can be extracted later when traffic patterns diverge.

### 9 Launch Services

| # | Launch Service | Merged Components | Rationale |
|---|---------------|-------------------|-----------|
| 1 | BFF | BFF (unchanged) | WebSocket hub, aggregation layer — unique runtime profile |
| 2 | Identity & Access | Identity & Access (unchanged) | Security-critical, isolated auth domain |
| 3 | Credential & Resource | Credential & Resource (unchanged) | Bursty scan workloads, distinct data store (DynamoDB + Secrets Manager) |
| 4 | Core Domain | Agent Management + Skill Registry + MOB Orchestration + Workspace | Same Aurora DB, always co-queried, identical scaling profile (CPU-based, medium), reduces inter-service calls to in-process calls |
| 5 | System Generator | System Generator (unchanged) | Distinct compute profile — high CPU/memory for LLM orchestration |
| 6 | Deployment & Runtime | Deployment & Runtime (unchanged) | Distinct lifecycle — SQS-driven build pipelines, Step Functions orchestration |
| 7 | Guardrail | Guardrail (unchanged) | Latency-critical path — content evaluation must not be impacted by unrelated load |
| 8 | Observability | Monitoring & Alerting + Logging & Tracing + Notification | All read from CloudWatch/EventBridge, similar throughput patterns, shared infrastructure dependencies |
| 9 | Audit & Governance | Centralized Audit Platform + Admin & Governance | Both admin-facing, batch-oriented workloads, low request rate, can share a single task definition |

### Deferred Services

- **Phase 2**: Platform Copilot, Knowledge Base Service, Cost Intelligence & Metering — these features are not required for initial launch and can be added as independent services when needed.
- **Phase 3**: Service extraction — when traffic patterns diverge within a merged service (e.g., Monitoring ingestion outpaces Notification throughput), extract the component into its own service. Monitor per-component metrics within each merged service to identify extraction triggers.

## 12. Service Extraction Triggers

The launch consolidation (section 11) merges 18 logical services into 9 deployed services. The following table defines **when** to extract a consolidated service back into independent microservices.

| Consolidated Service | Extract When | Signal |
|---------------------|-------------|--------|
| Core Domain → Agent Management | Agent CRUD load diverges from Workspace queries | Agent API p95 > 500ms while Workspace API is healthy |
| Core Domain → Skill Registry | Skill approval workflow becomes high-volume | >100 Skill submissions/day requiring a dedicated processing queue |
| Core Domain → MOB Orchestration | MOB configuration becomes independently complex | MOB config API develops its own scaling requirements separate from Agent/Workspace |
| Observability → Logging | Log ingestion volume requires a dedicated pipeline | >10GB/day log volume saturating shared ingestion |
| Observability → Notification | Notification fanout causes queue buildup | Notification delivery latency > 30 seconds |
| Audit & Governance → Admin | Security scanning becomes compute-intensive | Scan duration > 30 minutes blocking other Admin operations |

**General extraction rule**: extract a service when any of these conditions are met:

1. **Scaling profiles measurably diverge** — one component needs 10x the compute of its sibling within the same deployment unit, and auto-scaling the shared unit wastes resources.
2. **Deployment coupling causes friction** — team A is blocked from shipping because team B's changes in the same service are not ready, and this happens more than twice per sprint.
3. **Technology mismatch** — a specific component needs a different runtime or language for performance reasons (e.g., rewriting the Guardrail evaluation engine in Go/Rust while the management plane stays in Python).
