# A2TW — Deployment to a Fresh AWS Account

This directory holds the CDK infrastructure-as-code and orchestration scripts
needed to stand up Agent2TheWorld in a brand-new AWS account.

## Layout

```
infra/cdk/              CDK TypeScript app (9 stacks)
  bin/app.ts            Entry point — reads envName context
  config/               Per-environment config (dev/staging/prod)
  lib/                  Stack implementations
scripts/deploy/         Orchestration scripts (bash)
  00-preflight.sh       Verify prerequisites
  01-bootstrap.sh       CDK bootstrap + deploy all 9 stacks
  02-seed-secrets.sh    Create Secrets Manager entries
  03-migrate-db.sh      Run schema + migrations via one-off ECS task
  04-build-and-push.sh  Zip source, upload to S3, trigger CodeBuild
  05-deploy-services.sh Force new ECS deployment on all 8 services
  06-deploy-frontend.sh Build SPA, S3 sync, CloudFront invalidate
  07-smoke-test.sh      HTTP probe every endpoint
  deploy-all.sh         Full pipeline, idempotent
  99-teardown.sh        Destroy non-prod environments
```

## Stacks

| Stack | Purpose |
|-------|---------|
| `A2TW-{env}-Networking` | VPC, 2–3 AZ public/private/isolated subnets, NAT, 9 VPC endpoints |
| `A2TW-{env}-Security` | KMS key, ECS task/execution roles, AgentCore runtime role |
| `A2TW-{env}-Storage` | S3 buckets: source, artifacts (KMS), data (KMS), frontend |
| `A2TW-{env}-ECR` | 8 ECR repos with lifecycle policies |
| `A2TW-{env}-Database` | Aurora PG 16 Serverless v2, ElastiCache Redis, 3 DynamoDB tables |
| `A2TW-{env}-CodeBuild` | Build project wired to `buildspec.yml` with S3 source |
| `A2TW-{env}-ECS` | Fargate cluster, ALB (HTTP), 8 services, autoscaling, migration task def |
| `A2TW-{env}-Frontend` | S3 + CloudFront for SPA; `/api/*` proxied to ALB |
| `A2TW-{env}-Monitoring` | Alarms (ALB 5xx, RDS CPU, Redis evictions), SNS topic, dashboard |

## Deploy to a new AWS account

### Step 0 — prerequisites (manual, one-time)

1. **Install local tools**: Node 18+, npm, aws CLI v2, Docker, pnpm, jq, zip, git, openssl.
2. **AWS auth** — `aws configure` or `aws sso login`. The deploying identity needs broad admin (or at minimum `AdministratorAccess` equivalent for first run).
3. **Bedrock model access** — manually request access in the target region:
   `https://<region>.console.aws.amazon.com/bedrock/home#/modelaccess`
   Required: Claude Opus 4.x, Sonnet 4.x, Haiku 4.x. This is AWS-side, not a CDK resource.
4. **AgentCore enablement** — AgentCore is auto-enabled in regions where it is GA. Confirm by running `aws bedrock-agentcore list-agent-runtimes` (empty result = OK; `AccessDenied` = not enabled in region).
5. **Region choice** — current dev uses `us-east-1`. Stacks assume this but support override via `CDK_DEFAULT_REGION`.

### Step 1 — deploy everything

```bash
cd /path/to/agent2theWorld
export ENV_NAME=dev            # dev | staging | prod
export AWS_REGION=us-east-1

./scripts/deploy/deploy-all.sh
```

`deploy-all.sh` chains every phase. It is idempotent — re-run if a step fails.

### Step 2 — verify

```bash
./scripts/deploy/07-smoke-test.sh
```

Outputs the ALB DNS (HTTP) and CloudFront domain (HTTPS).

## Phased deploy (for debugging)

Run sub-scripts individually:

```bash
./scripts/deploy/00-preflight.sh
./scripts/deploy/01-bootstrap.sh          # 15–25 min first time
./scripts/deploy/02-seed-secrets.sh
./scripts/deploy/04-build-and-push.sh     # 8–12 min
./scripts/deploy/03-migrate-db.sh
./scripts/deploy/05-deploy-services.sh    # 5–10 min
./scripts/deploy/06-deploy-frontend.sh
./scripts/deploy/07-smoke-test.sh
```

## Local frontend dev against deployed backend

Two supported modes:

**A) Direct-to-ALB (current pattern, HTTP only):**
```bash
cd frontend
VITE_API_BASE="http://$(aws cloudformation describe-stacks \
  --stack-name A2TW-dev-ECS \
  --query 'Stacks[0].Outputs[?OutputKey==`AlbDnsName`].OutputValue' --output text)" \
  pnpm --filter user-portal dev
```
CORS is permitted because the CloudFront stack's CORS policy whitelists `http://localhost:3000` in dev/staging configs (`config/dev.ts` → `frontend.allowLocalDevOrigin: true`).

**B) Via CloudFront (HTTPS, same-origin):**
Update `frontend/packages/user-portal/vite.config.ts` proxy target to the CloudFront domain. No CORS needed because CloudFront proxies `/api/*` to the ALB on the same origin.

## Teardown (non-prod)

```bash
ENV_NAME=dev ./scripts/deploy/99-teardown.sh
```

Aurora and S3 buckets are deleted in non-prod. Prod has `RETAIN` removal policies — delete stacks manually via the AWS console.

## Configuration

Edit `infra/cdk/config/{dev,staging,prod}.ts` to change CPU/memory/scaling/retention.
Each environment uses a distinct VPC CIDR:
- dev     `10.20.0.0/16`
- staging `10.30.0.0/16`
- prod    `10.40.0.0/16`

## Cost notes (dev baseline, us-east-1, ~30 day run)

| Resource | Approx monthly |
|----------|----------------|
| Aurora Serverless v2 (0.5 ACU idle) | $50–90 |
| ElastiCache `cache.t4g.micro` | ~$12 |
| ECS Fargate (8 × 256/512) | $60–100 |
| NAT Gateway (1 AZ) | ~$33 + data |
| ALB | ~$18 + LCU |
| CloudFront (low traffic) | ~$1 |
| VPC interface endpoints (7) | ~$50 |
| Data transfer / storage | $5–20 |

Rough dev total: **$230–330/month**. Prod is ~3–5× due to multi-AZ, larger Redis, more Fargate tasks, longer log retention.

## Troubleshooting

- **Build fails with `no such image`** — first CodeBuild run creates the images; subsequent ECS deploys will succeed after Step 4 completes.
- **Aurora secret rotation** — not enabled by default. Enable via Secrets Manager console after first deploy if required.
- **Migration task hangs** — check `/ecs/a2tw-{env}/migration` CloudWatch log group; most common cause is Aurora SG not yet reachable (wait 2–3 min post-DB-stack deploy and re-run).
- **CloudFront 5xx on `/api/*`** — viewer-protocol-policy is `REDIRECT_TO_HTTPS`, but the origin (ALB) is HTTP-only. CloudFront fetches origin via HTTP internally — this is correct. If you see 5xx, check the ECS service is healthy (`07-smoke-test.sh`).
