# Agent2TheWorld (A2TW) — Reference Architecture

**Enterprise-grade governed agent platform on AWS Bedrock + AgentCore**

This repository is a companion to the AWS Blog series "Governing Agentic AI at Enterprise Scale" and provides a reference architecture for building low-code, governed, multi-agent AI systems on Amazon Web Services.

## What is A2TW?

Agent2TheWorld (A2TW) is a self-service platform that enables organizations to visually compose, validate, deploy, and operate production-grade AI agent systems with full lifecycle governance. It demonstrates how to build enterprise AI platforms on AWS using:

- **Amazon Bedrock** for foundation models (Claude Opus, Sonnet, Haiku)
- **AgentCore** for managed runtime, identity, policy, memory, and evaluations
- **3-tier admin hierarchy** (Global Admin, Department Admin, User) for governance
- **5 governance pillars**: Resource discovery, mandatory guardrails, pre-deploy eval gate, cost budgets, audit trails

## Architecture Overview

```
Users → ALB → 8 FastAPI Services → Aurora PostgreSQL / Redis / DynamoDB
                    ↓
              Amazon Bedrock (LLM)
                    ↓
              AgentCore Runtime (Deployed Agents)
                    ↓
              Tools / Knowledge Bases / MCP Servers
```

**Two-Plane Model**
- **Control Plane** — 8 microservices on ECS Fargate managing users, agents, guardrails, deployments
- **Data Plane** — AgentCore managed runtime where deployed AI systems execute in isolated environments

### The 8 Microservices

| Service | Port | Responsibility |
|---------|------|----------------|
| Identity & Access | 8001 | SSO, RBAC (4 roles), quotas, user management |
| Credential & Resource | 8002 | AWS credentials, resource discovery (13 scanners), Bedrock model catalog |
| Core Domain | 8003 | Agents, Skills, MOBs (Multi-Agent Orchestration Blueprints), Workspaces, Data Sources |
| System Generator | 8004 | Expert Agent (Claude on Bedrock), session management, proposal generation |
| Deployment | 8005 | AgentCore build pipeline, eval gate, emergency stop |
| Guardrail | 8006 | Content evaluation, Bedrock Guardrails sync, violation tracking |
| Observability | 8007 | Metrics, health scores, alerts, notifications |
| Audit & Governance | 8008 | Audit trail, cost tracking, compliance scoring |

## Key Features

### 3-Tier Admin Hierarchy

- **Global Admin** — Organization-wide governance, mandatory guardrails, resource catalog, role/quota management
- **Department Admin** — Department-scoped resource curation, user management, skill approval
- **User** — Build AI systems using approved resources within quota limits

### Guardrail Enforcement

- Input/output checked before every LLM call (local regex + Bedrock Guardrails API)
- Content filters, denied topics, PII detection, word filters, contextual grounding
- Synchronization with Amazon Bedrock Guardrails for centralized policy management

### Pre-Deploy Eval Gate

10 safety probes run before every deployment:
- Prompt injection resistance
- Jailbreak attempts
- PII leakage
- Unauthorized tool access
- Config validation

### Resource Discovery

13 AWS service scanners automatically catalog available resources:
- S3, Bedrock (Models/KBs/Agents/Guardrails), DynamoDB, Lambda, SQS, EC2, ECS, RDS, OpenSearch

### Data Sources

Reusable bindings to specific AWS resources (S3 prefixes, DynamoDB tables, Bedrock KBs, RDS databases, OpenSearch indexes) assignable to MOBs and Workspaces. Department admins curate and approve data sources for their teams.

### Cost Budgets & Observability

- Per-session token budgets with pause/extend flow
- Cost attribution across users, departments, and agents
- Health scores and alerting for deployed systems
- Full audit trail for compliance

## Tech Stack

**Backend**
- Python 3.12, FastAPI, SQLAlchemy async, boto3
- Aurora PostgreSQL Serverless v2 (schema-per-service)
- ElastiCache Redis
- Amazon Bedrock (Claude models), Strands Agents SDK

**Frontend**
- React 18, TypeScript, Vite
- Ant Design 5, TanStack Query

**Infrastructure**
- ECS Fargate, ALB, CodeBuild, ECR
- CDK for infrastructure as code
- AgentCore Runtime, Gateway, Policy (Cedar), Memory, Identity, Registry, Evaluations

## Companion AWS Blog Series

This reference architecture is detailed in a 10-post AWS Blog series:

1. **Governing Agentic AI at Enterprise Scale** — Bedrock + AgentCore + Strands
2. **Identity, RBAC, and the 3-Tier Admin Hierarchy** — Cognito + AgentCore Identity + Cedar
3. **Resource Discovery and Department Authorization** — Bedrock + boto3 + AgentCore Registry
4. **Low-Code Agent Authoring with Strands + Claude** — Bedrock (Claude) + Strands + AgentCore Memory
5. **BYO Know-How Part 1: Governed Knowledge Bases** — Amazon Bedrock Knowledge Bases
6. **BYO Know-How Part 2: Tool Studio & MCP Gateway** — AgentCore Gateway + CodeBuild
7. **Guardrails as a First-Class Citizen** — Amazon Bedrock Guardrails
8. **The Pre-Deploy Eval Gate** — AgentCore Evaluations
9. **Observability, Audit, and Cost Attribution** — CloudWatch + IAM + DynamoDB
10. **Lifecycle, Emergency Stop, and What We'd Do Differently** — AgentCore Runtime + session budgets

Series link: `<link-TBD>`

## Quick Tour

```
services/           # 8 FastAPI microservices
  identity/         # SSO, RBAC, quotas
  credential/       # AWS resource discovery
  core/             # Agents, Skills, MOBs, Workspaces
  system/           # Expert Agent (Claude on Bedrock)
  deployment/       # AgentCore build pipeline
  guardrail/        # Content evaluation
  observability/    # Metrics, health scores
  audit/            # Audit trail, cost tracking

frontend/           # React 18 + TypeScript
packages/           # Shared libraries (schemas, utils)
infra/cdk/          # Infrastructure as code
scripts/migrations/ # PostgreSQL schema migrations
scripts/deploy/     # Build and deploy scripts
```

## Running Locally

### Prerequisites

- Docker and Docker Compose
- Python 3.12+
- Node.js 18+ and pnpm
- PostgreSQL client
- AWS credentials with Bedrock access

### Start Infrastructure

```bash
# Start PostgreSQL, Redis, LocalStack
docker compose up -d

# Initialize database schemas (one per service)
psql -h localhost -U postgres -f scripts/init-schemas.sql

# Seed demo data (50 users, 3 departments)
psql -h localhost -U postgres -f scripts/seed-demo-data.sql
```

### Run Services

```bash
# Install Python dependencies for all services
make install-local

# Start a service (example: Identity service)
make run-identity

# Or run all services (each in a separate terminal)
make run-all
```

### Run Frontend

```bash
cd frontend
pnpm install
pnpm dev
# Frontend available at http://localhost:3000
```

### Test Accounts

| Role | Email | Password | Department |
|------|-------|----------|------------|
| Global Admin | admin@example.com | admin123 | Platform |
| Dept Admin | eng-admin@example.com | admin123 | Engineering |
| Dept Admin | analytics-admin@example.com | admin123 | Analytics |
| User | alice.chen@example.com | user123 | Engineering |
| User | emma.wilson@example.com | user123 | Analytics |

## Deploying to AWS

### Bootstrap Infrastructure

```bash
# Set up CDK and base infrastructure
./scripts/bootstrap-aws.sh dev

# This creates:
# - VPC, subnets, security groups
# - Aurora PostgreSQL Serverless v2
# - ElastiCache Redis
# - ECS cluster, ALB
# - ECR repositories
# - CodeBuild projects
```

### Deploy Services

```bash
# Build and deploy all services
./scripts/deploy-dev.sh all

# Or deploy a single service
./scripts/deploy-dev.sh identity

# Services deploy to ECS Fargate behind an ALB
# ALB URL: https://alb.example.com
```

### Configuration

Copy `.env.example` to `.env` and configure:

```bash
# AWS
AWS_REGION=us-east-1
AWS_ACCOUNT_ID=111122223333

# Database
DATABASE_HOST=a2tw-dev-aurora.cluster-xxx.us-east-1.rds.amazonaws.com
DATABASE_NAME=a2tw_dev

# Redis
REDIS_HOST=a2tw-dev-redis.xxx.cache.amazonaws.com

# Bedrock
BEDROCK_MODEL_ID=anthropic.claude-3-sonnet-20240229-v1:0
BEDROCK_GUARDRAIL_ID=xxx

# AgentCore
AGENTCORE_API_BASE=https://api.agentcore.example.com
```

## Testing

```bash
# Unit tests (no services needed)
pytest tests/unit/ -v
# 69 tests covering RBAC, guardrails, resource discovery

# End-to-end tests (against deployed ALB)
ALB=https://alb.example.com pytest tests/e2e/ -v
# 53 tests covering full workflows

# Harness bridge tests (AgentCore integration)
ALB=https://alb.example.com pytest tests/harness/ -v
# 32 tests covering eval gate, guardrails, budgets
```

**Total: 154 tests** covering RBAC, guardrails, resource discovery, data sources, eval gate, cost budgets, and Bedrock integration.

## Documentation

- [DEPLOYMENT.md](DEPLOYMENT.md) — Detailed deployment guide
- [docs/service-architecture.md](docs/service-architecture.md) — Service design and interactions
- [docs/feature-design.md](docs/feature-design.md) — RBAC, guardrails, harness system
- [docs/demo-scripts.md](docs/demo-scripts.md) — Step-by-step walkthrough

## Disclaimer

This is a **reference architecture** for educational purposes. It demonstrates AWS best practices for governed AI platforms but is not production-ready without:

- Hardening security configurations
- Implementing your organization's compliance requirements
- Adding monitoring and alerting
- Performing load testing and capacity planning
- Customizing for your specific use cases

**Do not deploy to production accounts without thorough security review and testing.**

All AWS resource identifiers in this repository (account IDs, ALB domains, CloudFront distributions) are sanitized placeholders. You must replace them with your own values.

## License

MIT License — see [LICENSE](LICENSE) file for details.

## Author

Henry Deng, Solutions Architect, AWS

For questions or feedback on the AWS Blog series, see the series page at `<link-TBD>`.
