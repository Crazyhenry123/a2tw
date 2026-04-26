# Infrastructure & Deployment

## 1. AWS Infrastructure Topology

```
┌─── Internet ─────────────────────────────────────────────────────────────┐
│                                                                          │
│  Route 53 (DNS)                                                          │
│     │                                                                    │
│  CloudFront (CDN)                                                        │
│     ├── S3 Origin (User Portal SPA)                                      │
│     ├── S3 Origin (Admin Portal SPA)                                     │
│     └── API Gateway Origin (/api/*)                                      │
│            │                                                             │
│         WAF v2                                                           │
│            │                                                             │
│  ┌─── API Gateway (HTTP API) ──────────────────────────────────────┐     │
│  │  Cognito JWT Authorizer                                         │     │
│  │  Rate limiting / Throttling                                     │     │
│  └──────────────┬──────────────────────────────────────────────────┘     │
│                 │                                                        │
└─────────────────┼────────────────────────────────────────────────────────┘
                  │
┌─── VPC (10.0.0.0/16) ───────────────────────────────────────────────────┐
│                 │                                                        │
│  ┌── Public Subnets (10.0.1.0/24, 10.0.2.0/24) ──────────────────┐     │
│  │  NAT Gateway (x2, for AZ redundancy)                           │     │
│  │  ALB (internal, for service discovery)                         │     │
│  └────────────────────────┬───────────────────────────────────────┘     │
│                           │                                             │
│  ┌── Private Subnets (10.0.10.0/24, 10.0.11.0/24) ───────────────┐    │
│  │                        │                                        │    │
│  │  ECS Fargate Cluster                                           │    │
│  │  ┌─────────────────────────────────────────────────────────┐   │    │
│  │  │  Service Tasks (9 launch services × 2-8 tasks each)     │   │    │
│  │  │                                                         │   │    │
│  │  │  BFF Service (WebSocket)                                │   │    │
│  │  │  Identity & Access Service                              │   │    │
│  │  │  Credential & Resource Service                          │   │    │
│  │  │  Core Domain Service (Agent+Skill+MOB+Workspace)        │   │    │
│  │  │  System Generator Service                               │   │    │
│  │  │  Deployment & Runtime Service                           │   │    │
│  │  │  Guardrail Service                                      │   │    │
│  │  │  Observability Service (Monitoring+Logging+Notification) │   │    │
│  │  │  Audit & Governance Service (Audit+Admin)               │   │    │
│  │  └─────────────────────────────────────────────────────────┘   │    │
│  │                                                                │    │
│  │  Aurora PostgreSQL Cluster (Serverless v2)                     │    │
│  │  ElastiCache Redis (launch: t4g.medium; scale: r6g.large)      │    │
│  └────────────────────────────────────────────────────────────────┘    │
│                                                                        │
│  ┌── Isolated Subnets (10.0.20.0/24, 10.0.21.0/24) ──────────────┐   │
│  │  DynamoDB VPC Endpoint (Gateway)                                │   │
│  │  S3 VPC Endpoint (Gateway)                                      │   │
│  │  Bedrock VPC Endpoint (Interface)                               │   │
│  │  Secrets Manager VPC Endpoint (Interface)                       │   │
│  │  KMS VPC Endpoint (Interface)                                   │   │
│  │  STS VPC Endpoint (Interface)                                   │   │
│  │  CloudWatch VPC Endpoint (Interface)                            │   │
│  │  EventBridge VPC Endpoint (Interface)                           │   │
│  └────────────────────────────────────────────────────────────────┘   │
└───────────────────────────────────────────────────────────────────────┘
```

## 2. Environments

| Environment | Purpose | Account Strategy |
|-------------|---------|-----------------|
| **dev** | Active development | Shared dev account |
| **staging** | Pre-production validation | Dedicated staging account |
| **prod** | Production | Dedicated production account |

Each environment is a separate AWS account under an AWS Organization, with cross-account roles for CI/CD.

## 3. Infrastructure as Code

**AWS CDK (TypeScript)** for all infrastructure. Stack decomposition:

```
cdk/
├── bin/
│   └── app.ts                          # Entry point
├── lib/
│   ├── stacks/
│   │   ├── networking-stack.ts         # VPC, subnets, NAT, endpoints
│   │   ├── security-stack.ts           # KMS keys, IAM roles, Cognito
│   │   ├── storage-stack.ts            # Aurora, DynamoDB, S3, Redis
│   │   ├── compute-stack.ts            # ECS cluster, task definitions
│   │   ├── api-stack.ts               # API Gateway, CloudFront, WAF
│   │   ├── messaging-stack.ts          # EventBridge, SQS, SNS
│   │   ├── observability-stack.ts      # CloudWatch, X-Ray, OpenSearch
│   │   └── cicd-stack.ts              # CodePipeline, CodeBuild
│   └── constructs/
│       ├── fargate-service.ts          # Reusable ECS Fargate service construct
│       ├── dynamodb-table.ts           # Reusable DynamoDB table construct
│       └── s3-bucket.ts               # Reusable S3 bucket construct
└── config/
    ├── dev.ts
    ├── staging.ts
    └── prod.ts
```

## 4. CI/CD Pipeline

```
GitHub (monorepo)
    │
    ▼
CodePipeline
    │
    ├── Source Stage: GitHub webhook
    │
    ├── Build Stage (CodeBuild):
    │   ├── Lint + type check (frontend: ESLint, backend: ruff + mypy)
    │   ├── Unit tests (pytest, vitest)
    │   ├── Build Docker images (one per service)
    │   ├── Push to ECR
    │   └── CDK synth (validate templates)
    │
    ├── Deploy-Staging Stage:
    │   ├── CDK deploy to staging account
    │   ├── Integration tests
    │   └── E2E tests (Playwright)
    │
    ├── Manual Approval Gate
    │
    └── Deploy-Prod Stage:
        ├── CDK deploy to prod account
        ├── Blue/green ECS deployment
        ├── Health check validation
        └── Rollback on health check failure
```

## 5. Service Discovery & Communication

| Pattern | Technology | Use Case |
|---------|-----------|----------|
| Service Discovery | AWS Cloud Map (ECS service connect) | Service-to-service HTTP/gRPC |
| Sync Communication | HTTP (REST) via internal ALB | Standard API calls |
| High-performance Sync | gRPC | Permission checks, guardrail evaluation |
| Async Communication | EventBridge | Workflows, notifications, audit |
| Task Queues | SQS | Build pipeline stages, scan jobs |
| Orchestration | Step Functions | Multi-step deployment pipeline |

## 6. Scaling Strategy

| Service | Scaling Trigger | Min | Max |
|---------|----------------|-----|-----|
| BFF | WebSocket connection count | 2 | 8 |
| Identity & Access | CPU utilization > 60% | 2 | 8 |
| Credential & Resource | SQS queue depth (scan workers) | 2 | 6 |
| Core Domain (Agent+Skill+MOB+Workspace) | CPU utilization > 60% | 2 | 8 |
| System Generator | CPU utilization > 70% | 2 | 10 |
| Deployment & Runtime | SQS queue depth (build jobs) | 2 | 8 |
| Guardrail | Request count (latency-sensitive) | 3 | 12 |
| Observability (Monitoring+Logging+Notification) | EventBridge event rate | 2 | 8 |
| Audit & Governance (Audit+Admin) | CPU utilization > 60% | 2 | 4 |

Aurora PostgreSQL: Serverless v2 auto-scales ACUs (2-64 ACUs).
DynamoDB: On-demand capacity mode (auto-scales).
OpenSearch: Serverless (auto-scales OCUs).

## 7. Security Controls

| Control | Implementation |
|---------|---------------|
| Network isolation | Private subnets, security groups, NACLs |
| Encryption at rest | KMS-managed keys for all data stores |
| Encryption in transit | TLS 1.3 (ALB termination), mTLS between services (optional) |
| Secrets management | AWS Secrets Manager, no env-var secrets |
| IAM least privilege | Per-service task role with minimal permissions |
| DDoS protection | WAF + Shield Standard on CloudFront |
| VPC endpoints | Gateway endpoints for S3/DynamoDB; interface endpoints for Bedrock, KMS, etc. |
| Audit trail | All API calls logged; all data changes audited |

## 8. Disaster Recovery

| Component | Strategy | RPO | RTO |
|-----------|----------|-----|-----|
| Aurora PostgreSQL | Multi-AZ, automated backups, cross-region read replica | 5 min | 15 min |
| DynamoDB | Multi-AZ (built-in), PITR enabled, cross-region global tables (prod) | 0 | 0 (multi-AZ) |
| S3 | Cross-region replication (prod) | 15 min | 0 |
| ECS | Multi-AZ task placement, auto-replace unhealthy tasks | N/A | < 2 min |
| Redis (launch: t4g.medium, 3.1GB; scale trigger: upgrade to r6g.large when cache hit rate < 90% or memory > 80%) | Multi-AZ replication | N/A (cache) | < 1 min |

## 9. Cost Estimation (Production, Steady State)

| Component | Estimated Monthly Cost |
|-----------|----------------------|
| ECS Fargate (9 services, ~30-40 tasks avg) | $900 - $1,800 |
| Aurora PostgreSQL (8-32 ACUs) | $800 - $1,600 |
| DynamoDB (on-demand) | $200 - $500 |
| ElastiCache Redis (launch: t4g.medium x2; scale: r6g.large x2) | $120 (launch) |
| S3 (1TB) | $25 |
| CloudFront | $100 - $300 |
| API Gateway | $50 - $200 |
| OpenSearch Serverless | $500 - $1,000 |
| Bedrock (model invocations) | Variable — depends on usage |
| Other (KMS, SES, EventBridge, etc.) | $200 - $400 |
| **Total (excl. Bedrock)** | **$2,895 - $5,945/mo** |
