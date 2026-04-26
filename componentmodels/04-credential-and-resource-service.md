# Component Model: Credential & Resource Service

## 1. Overview

Manages the secure storage of user AWS credentials and performs permission-based resource discovery across AWS services. This is a security-critical service — credentials never leave encrypted storage except as ephemeral, scoped sessions.

## 2. Mapped User Stories

- **EP-02**: US-0201 (configure credentials), US-0202 (secure storage), US-0203 (resource discovery), US-0204 (Bedrock model catalog)

## 3. Responsibilities

1. **Credential Management**: accept, validate (STS), encrypt (KMS), store, rotate, and delete AWS credentials.
2. **Resource Discovery**: scan user's AWS account for available resources (S3, RDS, DynamoDB, Glue, Athena, Bedrock).
3. **Model Catalog**: list available Bedrock foundation models with metadata (pricing, capabilities, Region).
4. **Credential Proxy**: generate short-lived STS sessions for other services that need to act on behalf of users.

## 3.5 Responsibility Split with AgentCore Identity

| Credential Type | Managed By | Rationale |
|----------------|-----------|-----------|
| **User AWS credentials (AKSK)** | This service (Secrets Manager + KMS) | User-level account access for resource discovery; not used at agent runtime |
| **Tool credentials (OAuth tokens, API keys)** | AgentCore Identity Token Vault | Consumed by agents at runtime via Gateway credential injection |
| **Agent Workload Identities** | AgentCore Identity | Per-agent identity for agent-to-tool authentication |

When a user configures a tool credential (e.g., SaaS OAuth client), this service validates the format, then delegates storage to AgentCore Identity Token Vault via the AgentCore Adapter. The credential reference (not value) is stored in our Skill/Agent config.

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| Database | DynamoDB — credential metadata (never plaintext keys) |
| Encryption | AWS KMS — envelope encryption for user AWS credential values |
| Secret Storage | AWS Secrets Manager — user AWS credential payloads |
| Tool Credential Storage | AgentCore Identity Token Vault — tool OAuth/API key credentials |
| AWS SDK | boto3 (async via aiobotocore) |
| Cache | ElastiCache Redis — resource discovery results (5 min TTL) |

## 5. API Surface

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| POST | /api/v1/credentials | Store AWS credentials | US-0201 |
| GET | /api/v1/credentials | Get credential metadata (masked) | US-0201 |
| PUT | /api/v1/credentials | Rotate/update credentials | US-0202 |
| DELETE | /api/v1/credentials | Delete credentials | US-0202 |
| POST | /api/v1/credentials/validate | Validate via STS GetCallerIdentity | US-0201 |
| POST | /api/v1/credentials/tool | Store tool credential (delegates to AgentCore Identity Token Vault) | US-0201 |
| DELETE | /api/v1/credentials/tool/:id | Delete tool credential from Token Vault | US-0201 |
| GET | /api/v1/resources | List discovered resources (cached) | US-0203 |
| POST | /api/v1/resources/scan | Trigger fresh resource scan (async) | US-0203 |
| GET | /api/v1/resources/bedrock-models | List available Bedrock models | US-0204 |

### Internal APIs

| Method | Description | Callers |
|--------|-------------|---------|
| `GetTemporarySession(userId, scope)` | Generate scoped STS session | System Generator, Deployment, Knowledge Base |

## 6. Security Architecture

```
User submits credentials
    → HTTPS (TLS 1.3)
        → Service validates via STS GetCallerIdentity
        → KMS GenerateDataKey → data key (plaintext + encrypted)
        → Encrypt credential values with plaintext data key
        → Store encrypted credentials + encrypted data key in Secrets Manager
        → Store metadata (key ID suffix, region, last validated) in DynamoDB
        → Wipe plaintext data key from memory

Credential retrieval (internal only):
    → Service receives internal gRPC request with userId + scope
    → Fetch encrypted payload from Secrets Manager
    → KMS Decrypt → plaintext data key
    → Decrypt credentials
    → Call STS AssumeRole with scope restrictions
    → Return temporary scoped session (expires in 1 hour)
    → Wipe plaintext from memory
```

- No human (including admins) can view plaintext credentials.
- All access logged in audit trail via EventBridge.
- Credential values are never serialized to application logs.

## 7. Resource Discovery Flow

```
POST /resources/scan
    → EventBridge: ResourceScanRequested
    ← 202 Accepted + scanId

Async worker:
    → GetTemporarySession(userId, read-only)
    → Parallel scan:
        ├── S3: ListBuckets → GetBucketAcl per bucket
        ├── RDS: DescribeDBInstances
        ├── DynamoDB: ListTables → DescribeTable per table
        ├── Glue: GetDatabases
        ├── Athena: ListWorkGroups
        └── Bedrock: ListFoundationModels + ListModelAccessGrants
    → Aggregate results, cache in Redis
    → EventBridge: ResourceScanCompleted
        → BFF WebSocket → Browser (update UI)
```

## 8. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `CredentialStored` | New credential saved | Audit |
| `CredentialRotated` | Credential updated | Audit |
| `CredentialDeleted` | Credential removed | Audit, Agent Management |
| `ResourceScanCompleted` | Scan finished | BFF (WebSocket push) |
| `CredentialExpiringSoon` | Scheduled check: expires in <7 days | Notification |

## 9. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 0.5 vCPU / 1GB (scan workers: 1 vCPU / 2GB) |
| Min / Max tasks | 2 / 6 |
| VPC | Private subnet only — no public endpoint |
| IAM Role | KMS Decrypt, Secrets Manager Read/Write, STS AssumeRole |
