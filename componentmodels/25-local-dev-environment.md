# Local Development Environment

## 1. Overview

The local development environment replicates the full Agent2TheWorld production infrastructure on a developer's machine using Docker containers. Every AWS managed service used in production has a local stand-in:

- **PostgreSQL 16** replaces Aurora PostgreSQL Serverless v2
- **Redis 7** replaces ElastiCache
- **DynamoDB Local** replaces DynamoDB
- **LocalStack** replaces S3, EventBridge, SQS, SNS, Secrets Manager, and KMS
- **OpenSearch 2.12** (optional) replaces OpenSearch Serverless

All 9 launch services (see architecture overview, section 11) run as standard Python/Node processes on fixed local ports, communicating with the containerized data stores. The goal is a fully functional platform from `git clone` to running services in under 10 minutes.

## 2. Prerequisites

| Tool | Version | Purpose |
|------|---------|---------|
| Docker Desktop | 4.x+ | Runs all infrastructure dependencies |
| Python | 3.12+ | Backend services (FastAPI / Uvicorn) |
| Node.js | 20+ | Frontend portals, BFF service |
| pnpm | 9+ | Frontend package manager |
| AWS CLI | 2.x | Interacting with LocalStack endpoints |

Install the AWS CLI LocalStack profile by adding to `~/.aws/config`:

```ini
[profile localstack]
region = us-east-1
output = json
endpoint_url = http://localhost:4566
```

And to `~/.aws/credentials`:

```ini
[localstack]
aws_access_key_id = test
aws_secret_access_key = test
```

## 3. Quick Start

```bash
# 1. Clone and enter the repository
git clone <repo-url>
cd agent2theWorld

# 2. Start all infrastructure dependencies
docker-compose up -d

# 3. Wait for healthy containers (postgres, redis, localstack)
docker-compose ps   # all should show "healthy" or "running"

# 4. Install Python dependencies
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 5. Run database migrations (creates all 9 PostgreSQL schemas)
python scripts/migrate.py --all

# 6. Create DynamoDB tables
python scripts/create-dynamodb-tables.py

# 7. Seed test data (optional but recommended)
python scripts/seed.py

# 8. Install frontend dependencies
cd frontend/user-portal && pnpm install && cd ../..
cd frontend/admin-portal && pnpm install && cd ../..

# 9. Start all 9 backend services + 2 frontends
python scripts/dev-runner.py
```

To start services individually (useful for debugging a single service):

```bash
# Backend services (each in its own terminal)
cd services/bff && uvicorn main:app --port 8000 --reload
cd services/identity && uvicorn main:app --port 8001 --reload
cd services/credential && uvicorn main:app --port 8002 --reload
cd services/core-domain && uvicorn main:app --port 8003 --reload
cd services/system-generator && uvicorn main:app --port 8004 --reload
cd services/deployment && uvicorn main:app --port 8005 --reload
cd services/guardrail && uvicorn main:app --port 8006 --reload
cd services/observability && uvicorn main:app --port 8007 --reload
cd services/audit-governance && uvicorn main:app --port 8008 --reload

# Frontend portals
cd frontend/user-portal && pnpm dev    # http://localhost:3000
cd frontend/admin-portal && pnpm dev   # http://localhost:3001
```

## 4. Service Port Map

| # | Service | Port | Health Check | Merged Components |
|---|---------|------|-------------|-------------------|
| 1 | BFF | 8000 | `GET /health` | WebSocket hub, aggregation layer |
| 2 | Identity & Access | 8001 | `GET /health` | Identity & Access (standalone) |
| 3 | Credential & Resource | 8002 | `GET /health` | Credential & Resource (standalone) |
| 4 | Core Domain | 8003 | `GET /health` | Agent Mgmt + Skill Registry + MOB Orchestration + Workspace |
| 5 | System Generator | 8004 | `GET /health` | System Generator (standalone) |
| 6 | Deployment & Runtime | 8005 | `GET /health` | Deployment & Runtime (standalone) |
| 7 | Guardrail | 8006 | `GET /health` | Guardrail (standalone) |
| 8 | Observability | 8007 | `GET /health` | Monitoring + Logging + Notification |
| 9 | Audit & Governance | 8008 | `GET /health` | Audit Platform + Admin & Governance |
| — | User Portal (Vite) | 3000 | — | React SPA |
| — | Admin Portal (Vite) | 3001 | — | React SPA |

Verify all services are running:

```bash
for port in 8000 8001 8002 8003 8004 8005 8006 8007 8008; do
  echo "Port $port: $(curl -s http://localhost:$port/health | head -c 50)"
done
```

## 5. Local-to-Production Service Mapping

| Local Container | Port | Replaces (Production) | Notes |
|----------------|------|-----------------------|-------|
| `postgres` | 5432 | Aurora PostgreSQL Serverless v2 | Single instance, 9 schemas (identity, agents, skills, mobs, workspaces, generator, guardrails, knowledge, governance) |
| `redis` | 6379 | ElastiCache Redis | Single node, no replication |
| `dynamodb-local` | 8000 | DynamoDB | Shared DB mode, all tables in one file |
| `localstack` (s3) | 4566 | Amazon S3 | 9 buckets created by init script |
| `localstack` (sqs) | 4566 | Amazon SQS | Build pipeline queues, scan job queues |
| `localstack` (sns) | 4566 | Amazon SNS | Notification topics |
| `localstack` (events) | 4566 | Amazon EventBridge | Event bus with rules |
| `localstack` (secretsmanager) | 4566 | AWS Secrets Manager | Mock secrets for credential service |
| `localstack` (kms) | 4566 | AWS KMS | Mock encryption keys |
| `opensearch` (optional) | 9200 | OpenSearch Serverless | Only for log search development; start with `--profile opensearch` |

Services **not available locally** (see section 8 for workarounds):
- Amazon Bedrock (LLM / Knowledge Base)
- Amazon Cognito (user authentication)
- AgentCore (Identity, Gateway, Policy, Registry)
- AWS Step Functions (deployment orchestration)
- CloudWatch / X-Ray (metrics and tracing)

## 6. Environment Variables

Create a `.env` file in the project root. The `dev-runner.py` script and each service load this file automatically.

```bash
# =============================================================================
# Agent2TheWorld — Local Development Environment Variables
# =============================================================================

# --- General ---
ENVIRONMENT=local
LOG_LEVEL=DEBUG
SECRET_KEY=local-dev-secret-key-change-in-production

# --- PostgreSQL (Aurora replacement) ---
DATABASE_URL=postgresql://dev:devpassword@localhost:5432/agent2theworld
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=agent2theworld
POSTGRES_USER=dev
POSTGRES_PASSWORD=devpassword

# --- Redis (ElastiCache replacement) ---
REDIS_URL=redis://localhost:6379/0
REDIS_HOST=localhost
REDIS_PORT=6379

# --- DynamoDB Local ---
DYNAMODB_ENDPOINT=http://localhost:8000
DYNAMODB_REGION=us-east-1
AWS_ACCESS_KEY_ID=test
AWS_SECRET_ACCESS_KEY=test

# --- LocalStack (S3, SQS, SNS, EventBridge, Secrets Manager, KMS) ---
LOCALSTACK_ENDPOINT=http://localhost:4566
S3_ENDPOINT=http://localhost:4566
SQS_ENDPOINT=http://localhost:4566
SNS_ENDPOINT=http://localhost:4566
EVENTBRIDGE_ENDPOINT=http://localhost:4566
SECRETS_MANAGER_ENDPOINT=http://localhost:4566
KMS_ENDPOINT=http://localhost:4566
AWS_DEFAULT_REGION=us-east-1

# --- S3 Bucket Names ---
S3_BUCKET_AVATARS=a2tw-avatars-local
S3_BUCKET_SKILL_ARTIFACTS=a2tw-skill-artifacts-local
S3_BUCKET_KNOWLEDGE_DOCS=a2tw-knowledge-docs-local
S3_BUCKET_DEPLOYMENT_ARTIFACTS=a2tw-deployment-artifacts-local
S3_BUCKET_SYSTEM_SPECS=a2tw-system-specs-local
S3_BUCKET_BENCHMARK_DATASETS=a2tw-benchmark-datasets-local
S3_BUCKET_LOGS_ARCHIVE=a2tw-logs-archive-local
S3_BUCKET_AUDIT_ARCHIVE=a2tw-audit-archive-local
S3_BUCKET_REPORTS=a2tw-reports-local

# --- EventBridge ---
EVENT_BUS_NAME=agent2theworld-local

# --- Authentication (mock mode for local dev) ---
AUTH_MODE=mock
# When AUTH_MODE=mock, the Identity service issues unsigned JWTs locally.
# Set AUTH_MODE=cognito and provide the values below to use a real Cognito pool.
# COGNITO_USER_POOL_ID=us-east-1_XXXXXXXXX
# COGNITO_CLIENT_ID=xxxxxxxxxxxxxxxxxxxxxxxxxx
# COGNITO_REGION=us-east-1

# --- Bedrock (mock mode for local dev) ---
BEDROCK_MODE=mock
# When BEDROCK_MODE=mock, services return canned LLM responses.
# Set BEDROCK_MODE=live and ensure AWS credentials have Bedrock access for real models.
# BEDROCK_REGION=us-east-1
# BEDROCK_MODEL_ID=anthropic.claude-3-sonnet-20240229-v1:0

# --- AgentCore (mock mode for local dev) ---
AGENTCORE_MODE=mock
# When AGENTCORE_MODE=mock, deployment service stubs AgentCore calls.
# Set AGENTCORE_MODE=live and provide endpoint for dev account integration.
# AGENTCORE_ENDPOINT=https://agentcore.us-east-1.amazonaws.com

# --- OpenSearch (optional, only if running with --profile opensearch) ---
# OPENSEARCH_ENDPOINT=http://localhost:9200

# --- Service URLs (for inter-service communication) ---
BFF_URL=http://localhost:8000
IDENTITY_SERVICE_URL=http://localhost:8001
CREDENTIAL_SERVICE_URL=http://localhost:8002
CORE_DOMAIN_SERVICE_URL=http://localhost:8003
SYSTEM_GENERATOR_SERVICE_URL=http://localhost:8004
DEPLOYMENT_SERVICE_URL=http://localhost:8005
GUARDRAIL_SERVICE_URL=http://localhost:8006
OBSERVABILITY_SERVICE_URL=http://localhost:8007
AUDIT_GOVERNANCE_SERVICE_URL=http://localhost:8008
USER_PORTAL_URL=http://localhost:3000
ADMIN_PORTAL_URL=http://localhost:3001
```

## 7. Common Tasks

### Running Migrations

```bash
# Run all migrations (creates/updates all 9 PostgreSQL schemas)
python scripts/migrate.py --all

# Run migrations for a single schema
python scripts/migrate.py --schema identity
python scripts/migrate.py --schema agents
python scripts/migrate.py --schema skills
python scripts/migrate.py --schema mobs
python scripts/migrate.py --schema workspaces
python scripts/migrate.py --schema generator
python scripts/migrate.py --schema guardrails
python scripts/migrate.py --schema knowledge
python scripts/migrate.py --schema governance

# Rollback last migration
python scripts/migrate.py --schema identity --rollback
```

### Seeding Test Data

```bash
# Seed all test data (users, roles, agents, skills, workspaces, etc.)
python scripts/seed.py

# Seed specific domain
python scripts/seed.py --domain identity    # Creates test users and roles
python scripts/seed.py --domain agents      # Creates sample agents with skill bindings
python scripts/seed.py --domain workspaces  # Creates workspaces with MOBs attached
```

### Running Tests

```bash
# Run all backend tests
pytest

# Run tests for a single service
pytest services/identity/tests/
pytest services/core-domain/tests/

# Run with coverage
pytest --cov=services --cov-report=html

# Run frontend tests
cd frontend/user-portal && pnpm test
cd frontend/admin-portal && pnpm test

# Run E2E tests (requires all services running)
cd frontend/e2e && pnpm playwright test
```

### Accessing LocalStack S3

```bash
# List buckets
aws --profile localstack s3 ls

# Upload a file
aws --profile localstack s3 cp myfile.txt s3://a2tw-skill-artifacts-local/

# List objects in a bucket
aws --profile localstack s3 ls s3://a2tw-skill-artifacts-local/
```

### Accessing LocalStack EventBridge

```bash
# List event buses
aws --profile localstack events list-event-buses

# List rules on the local bus
aws --profile localstack events list-rules --event-bus-name agent2theworld-local

# Put a test event
aws --profile localstack events put-events --entries '[
  {
    "Source": "agent2theworld.identity",
    "DetailType": "UserCreated",
    "Detail": "{\"userId\": \"test-123\", \"email\": \"dev@example.com\"}",
    "EventBusName": "agent2theworld-local"
  }
]'
```

### Enabling OpenSearch Locally

```bash
# Start all services including OpenSearch
docker-compose --profile opensearch up -d

# Verify OpenSearch is running
curl http://localhost:9200

# Set the environment variable so the Observability service connects
export OPENSEARCH_ENDPOINT=http://localhost:9200
```

### Viewing Logs

```bash
# Follow logs from all Docker containers
docker-compose logs -f

# Follow logs from a specific container
docker-compose logs -f postgres
docker-compose logs -f localstack

# Backend service logs go to stdout when running with --reload
# Use the dev-runner.py output or individual terminal windows
```

### Resetting the Local Environment

```bash
# Stop all containers and remove volumes (full reset)
docker-compose down -v

# Restart fresh
docker-compose up -d
python scripts/migrate.py --all
python scripts/create-dynamodb-tables.py
python scripts/seed.py
```

## 8. Known Limitations

### No AgentCore Locally

AgentCore (Identity, Gateway, Policy, Registry) is an AWS-managed service with no local emulator. For local development:

- **Mock mode** (default): The Deployment service stubs all AgentCore API calls and returns simulated responses. Workload Identities, Cedar policy evaluations, and Gateway registrations are no-ops that return success.
- **Dev account mode**: Set `AGENTCORE_MODE=live` and provide valid AWS credentials with AgentCore access. Deployment operations will hit the real AgentCore APIs in the shared dev account.

### No Bedrock Locally

Amazon Bedrock (LLM invocations, guardrail evaluation, knowledge base RAG) has no local substitute.

- **Mock mode** (default): Services return canned/deterministic responses for LLM calls. The System Generator returns a pre-built system proposal. Guardrail content checks always pass.
- **Dev account mode**: Set `BEDROCK_MODE=live` with appropriate AWS credentials. LLM calls will use real models and incur API costs.

### No Cognito Locally

Amazon Cognito (user pools, hosted UI, JWT issuance) has no full local emulator.

- **Mock mode** (default): The Identity service runs a local JWT issuer. It generates unsigned or locally-signed tokens accepted by all services. Login bypasses Cognito entirely — use `POST /auth/mock-login` with any email to get a token.
- **Dev account mode**: Set `AUTH_MODE=cognito` with real Cognito pool details. Requires the Cognito user pool to exist in the dev account.

### LocalStack EventBridge Limitations

- Not all EventBridge rule patterns are supported (e.g., complex content-based filtering with `$or` may not match).
- EventBridge Scheduler is not available in LocalStack Community Edition.
- For full EventBridge fidelity, test critical event routing in the staging environment.

### Step Functions Not Available

AWS Step Functions (used for deployment orchestration in production) are not emulated locally. The Deployment service uses a synchronous fallback that executes pipeline steps sequentially instead of through a state machine.

### Single-Node Data Stores

All local data stores run as single instances with no replication. Behaviors that depend on multi-AZ failover, read replicas, or DynamoDB global tables cannot be tested locally.
