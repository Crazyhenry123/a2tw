# Agent2TheWorld — Deployment Guide

## Current Deployment (dev)

| Resource | Value |
|----------|-------|
| **ALB URL** | `http://alb.example.com` |
| **ECS Cluster** | `a2tw-dev` |
| **Region** | `us-east-1` |
| **Account** | `177873418135` |
| **Aurora Cluster** | `a2tw-dev` (PostgreSQL 16, Serverless v2) |
| **Redis** | ElastiCache, `cache.t4g.micro` |
| **DynamoDB Tables** | `a2tw-dev-audit-events`, `a2tw-dev-notifications`, `a2tw-dev-cost-tracking` |
| **Source S3** | `a2tw-dev-source-177873418135/source/latest.zip` |
| **Git Remote** | `ssh.gitlab.aws.dev:psaprojects/agent2theWorld.git` |
| **Last Deploy** | 2026-04-14, commit `0008afa` |
| **Dockerfile Base** | `public.ecr.aws/docker/library/python:3.12-slim-bookworm` (ECR Public Gallery) |

---

## Architecture Overview

```
Internet
    |
    v
[ALB :80] ─── path-based routing ───┐
    |                                 |
    ├─ /health, /api/v1/auth*,       ├─ identity:8001
    |  /api/v1/profile*,             |
    |  /api/v1/profile/resources*,   |
    |  /api/v1/admin*,               |
    |  /api/v1/internal*             |
    |                                 |
    ├─ /api/v1/credentials*,         ├─ credential:8002
    |  /api/v1/resources*            |
    |                                 |
    ├─ /api/v1/agents*,              ├─ core-domain:8003
    |  /api/v1/skills*,              |
    |  /api/v1/mobs*,               |
    |  /api/v1/workspaces*           |
    |                                 |
    ├─ /api/v1/sessions*,            ├─ system-generator:8004
    |  /api/v1/proposals*,           |
    |  /api/v1/memory*               |
    |                                 |
    ├─ /api/v1/deployments*,         ├─ deployment:8005
    |  /api/v1/versions*             |
    |                                 |
    ├─ /api/v1/guardrails*           ├─ guardrail:8006
    |                                 |
    ├─ /api/v1/metrics*,             ├─ observability:8007
    |  /api/v1/alerts*,              |
    |  /api/v1/notifications*        |
    |                                 |
    └─ /api/v1/audit*,               └─ audit-governance:8008
       /api/v1/usage*,
       /api/v1/security*,
       /api/v1/cost*,
       /api/v1/compliance*

All services connect to:
  ├─ Aurora PostgreSQL (private subnet)
  ├─ ElastiCache Redis (private subnet)
  ├─ DynamoDB (via VPC endpoint)
  └─ S3, EventBridge, Secrets Manager (via VPC endpoints)
```

---

## Services

| Service | Port | Schemas | Purpose |
|---------|------|---------|---------|
| **identity** | 8001 | `identity` | SSO login, RBAC, quotas, dept admin, internal auth, user resource catalog |
| **credential** | 8002 | `credentials` | AWS credential storage, Bedrock model catalog, resource scanning |
| **core-domain** | 8003 | `agents`, `skills`, `mobs`, `workspaces` | Agent CRUD, skill marketplace, MOB teams, workspace management (with MCP server + KB bindings) |
| **system-generator** | 8004 | `generator` | Sessions (with history persistence), proposals, memory, expert agent with SSE streaming |
| **deployment** | 8005 | `deployments` | Build pipeline, deployment to AgentCore, emergency stop, rollback |
| **guardrail** | 8006 | `guardrails` | Guardrails, content evaluation, PII detection, prompt injection scanning |
| **observability** | 8007 | `observability` | Metrics, alerts, notifications, health scores |
| **audit-governance** | 8008 | `governance` | Audit events (user/dept/admin scoped), usage analytics, cost tracking, budgets, security scans, compliance |

---

## CDK Stacks (10)

| Stack | Resources | Depends On |
|-------|-----------|------------|
| **Networking** | VPC, subnets, NAT, 7 VPC endpoints | - |
| **Security** | KMS key, AgentCore role | Networking |
| **Storage** | S3 data bucket | Security |
| **AgentCore** | Bedrock AgentCore runtime | Networking, Security |
| **Api** | API Gateway, Lambda proxy | Networking, Security, AgentCore |
| **ECR** | 8 ECR repositories | - |
| **Database** | Aurora PostgreSQL, Redis, 3 DynamoDB tables | Networking, Security |
| **CodeBuild** | Build project, S3 source bucket | ECR |
| **ECS** | Fargate cluster, ALB, 8 services, CloudMap | Networking, ECR, Database |
| **Monitoring** | Dashboard, alarms, SNS, EventBridge | ECS |

---

## Authentication

All user-facing endpoints require the `X-Dev-User-Id` header (dev mode, replaces Cognito SSO).

```bash
# Login to get user_id
curl -X POST http://{ALB}/api/v1/auth/dev-login \
  -H 'Content-Type: application/json' \
  -d '{"email":"user@example.com","display_name":"User","department":"Engineering","job_title":"Engineer"}'

# Use returned user_id for subsequent requests
curl http://{ALB}/api/v1/profile \
  -H 'X-Dev-User-Id: {user_id}'
```

There are 4 role levels: `superadmin` (0), `dept_admin` (1), `user` (2), `readonly` (3).

Admin endpoints require a user with `role_level <= 1` (superadmin or dept_admin).

Internal endpoints (`/api/v1/internal/*`) have no auth (service-to-service only).

---

## Deploy Code Changes

### Quick Deploy (Recommended)

> **Note:** CodeBuild uses S3 source (not git directly). You must upload a source archive
> to S3 before triggering the build. Use `git archive` or `zip` to create the archive.

```bash
# 1. Push code to GitLab
git push origin main

# 2. Upload source and trigger build (CodeBuild pulls from S3, not git)
cd /Users/elideng/projects/agent2theWorld
git archive --format=zip HEAD -o /tmp/a2tw-source.zip
aws s3 cp /tmp/a2tw-source.zip s3://a2tw-dev-source-177873418135/source/latest.zip
make deploy-dev

# 3. Monitor build
make build-status

# 4. Force ECS to pull new images
aws ecs update-service --cluster a2tw-dev --service {service-name} --force-new-deployment
```

### Force Redeploy All Services

```bash
for svc in identity credential core-domain system-generator deployment guardrail observability audit-governance; do
  aws ecs update-service --cluster a2tw-dev --service $svc --force-new-deployment
done
```

---

## Database Migrations

**Pattern:** Upload SQL to S3, then run a one-off ECS Fargate task (`a2tw-migration`) with `assignPublicIp=ENABLED`.

```bash
# 1. Upload migration SQL to S3
aws s3 cp migrations/V042_add_user_resources.sql \
  s3://a2tw-dev-source-177873418135/migrations/V042_add_user_resources.sql

# 2. Get task definition for the migration task
TASK_DEF=$(aws ecs describe-task-definition --task-definition a2tw-migration \
  --query 'taskDefinition.taskDefinitionArn' --output text)

# 3. Run migration (assignPublicIp=ENABLED required for NAT-less subnets)
aws ecs run-task --cluster a2tw-dev --task-definition "$TASK_DEF" --launch-type FARGATE \
  --network-configuration '{"awsvpcConfiguration":{"subnets":["subnet-093f9624e3bdce47e"],"securityGroups":["sg-0cb9739a869dc8391"],"assignPublicIp":"ENABLED"}}' \
  --overrides '{"containerOverrides":[{"name":"migration","command":["python3","-c","YOUR_MIGRATION_SCRIPT"]}]}'
```

Alternatively, run ad-hoc migrations using any service's task definition:

```bash
TASK_DEF=$(aws ecs describe-services --cluster a2tw-dev --services system-generator \
  --query 'services[0].taskDefinition' --output text)

aws ecs run-task --cluster a2tw-dev --task-definition "$TASK_DEF" --launch-type FARGATE \
  --network-configuration '{"awsvpcConfiguration":{"subnets":["subnet-093f9624e3bdce47e"],"securityGroups":["sg-0cb9739a869dc8391"],"assignPublicIp":"ENABLED"}}' \
  --overrides '{"containerOverrides":[{"name":"system-generator","command":["python3","-c","YOUR_MIGRATION_SCRIPT"]}]}'
```

---

## Monitoring

```bash
# Check service health
curl http://alb.example.com/health

# View ECS service status
aws ecs describe-services --cluster a2tw-dev --services identity credential core-domain \
  system-generator deployment guardrail observability audit-governance \
  --query 'services[].{Name:serviceName,Running:runningCount,Status:status}'

# Tail service logs
aws logs tail /ecs/a2tw-dev --follow --filter-pattern "ERROR"

# Run test suite
python3 tests/test_backend_services.py
```

---

## Dev/Prod Differences

| Setting | Dev | Prod |
|---------|-----|------|
| Task CPU | 256 | 512 |
| Task Memory | 512 MiB | 1024 MiB |
| Desired count | 1 | 2 |
| Max scaling | 2 | 10 |
| Aurora min ACU | 0.5 | 2 |
| Aurora max ACU | 8 | 32 |
| Redis | cache.t4g.micro | cache.r7g.large |
| Log retention | 2 weeks | 3 months |
| Container Insights | Off | On |
| ALB 5xx alarm | > 50 | > 10 |
| Backup retention | 7 days | 35 days |

---

## Infrastructure Notes

- **Docker Hub rate limits**: Solved by switching the Dockerfile base image from Docker Hub to ECR Public Gallery (`public.ecr.aws/docker/library/python:3.12-slim-bookworm`). CodeBuild pulls from ECR Public without rate-limit issues.
- **CodeBuild source**: CodeBuild is configured with an S3 source (not a git clone). You must `git archive | aws s3 cp` (or zip + upload) before triggering a build. The source bucket is `a2tw-dev-source-177873418135/source/latest.zip`.
- **Migration pattern**: Upload SQL to S3, then trigger an ECS run-task on `a2tw-migration` with `assignPublicIp=ENABLED` (required because migration tasks run in public subnets without NAT).
- **Sessions endpoint**: `GET /api/v1/sessions` now supports listing sessions by workspace via query parameter.

---

## Test Suite

**Total: 306 tests**

| Suite | File(s) | Count |
|-------|---------|-------|
| Backend integration | `tests/test_backend_services.py` | 100 |
| RBAC security | `tests/rbac/test_phase1` through `test_phase10` | 154 |
| Admin hierarchy | `tests/rbac/test_3layer_admin_hierarchy.py` | 52 |

```bash
# Run backend integration tests
python3 tests/test_backend_services.py

# Run RBAC security tests
python3 -m pytest tests/rbac/

# Run admin hierarchy tests
python3 -m pytest tests/rbac/test_3layer_admin_hierarchy.py

# Results written to tests/test_results.json
```

Covers: 40 use cases, 8 services, 106 API endpoints, CRUD operations, auth flows, guardrail evaluation, E2E integration, negative/edge cases, RBAC enforcement across all 4 role levels, department-scoped admin operations.
