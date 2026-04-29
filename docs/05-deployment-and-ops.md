# 05 — Deployment & operations

How A2TW code goes from a laptop to a running ECS task. For account-specific dev values (ALB URL, account IDs, cluster names) see the root [`DEPLOYMENT.md`](../DEPLOYMENT.md).

## The pipeline at a glance

```
laptop                    CodeBuild              ECS
  │                           │                   │
  │  scripts/deploy/04        │                   │
  ├──► git archive HEAD       │                   │
  ├──► zip → S3 source bucket │                   │
  ├──► aws codebuild start ───┼──► buildspec.yml  │
  │                           │     docker build  │
  │                           │     push ECR      │
  │                           │                   │
  │  scripts/deploy/05        │                   │
  ├─────────────────────────────────────► cdk deploy ecs-stack
  │                                            │
  │                                            └─► task-definition updated
  │                                                rolling restart (blue/green)
  ▼
  done
```

Every step is a script in `scripts/deploy/`. The scripts are idempotent where possible — rerun them, they'll detect work already done and skip.

## scripts/deploy/ in order

| Script | Purpose |
|--------|---------|
| `00-preflight.sh` | Verify local tools (aws/jq/node/docker/pnpm), AWS credentials, CDK bootstrap, Bedrock model access, Fargate service quota. |
| `01-bootstrap.sh` | Deploy all CDK stacks in dependency order — networking → security → database → ecr → codebuild → ecs → frontend → monitoring. Idempotent. |
| `02-seed-secrets.sh` | Push app-level secrets into Secrets Manager (Bedrock model IDs, JWT signing keys). Uses dev-only defaults if secrets don't exist yet. |
| `03-migrate-db.sh` | Run `scripts/init-schemas.sql` + every file under `scripts/migrations/` against Aurora via a one-off ECS Fargate task. **Not yet idempotent for init-schemas** (risk item R-013 in `dev_journal/risk-backlog.md`). |
| `04-build-and-push.sh` | `git archive HEAD` → zip → `s3://a2tw-{env}-source-{account}/source/latest.zip` → `aws codebuild start-build`. Wait for completion. |
| `05-deploy-services.sh` | `cdk deploy a2tw-{env}-ecs-stack` — rolling restart of all 8 services with the fresh image tag. |
| `06-deploy-frontend.sh` | `pnpm build` inside `frontend/packages/user-portal` and `admin-portal` → `aws s3 sync` → CloudFront invalidation. |
| `07-smoke-test.sh` | `curl` the `/health` endpoint through CloudFront for every service. Fails fast. |
| `99-teardown.sh` | Destroy all CDK stacks in reverse order. Gated on confirmation. |
| `deploy-all.sh` | Orchestration wrapper — runs 00 → 07 sequentially. Use this for a full refresh. |

## The "happy path" deploy

Preconditions (once per account):
1. `./scripts/bootstrap-aws.sh dev` — runs `00` + `01` + `02`.
2. `./scripts/deploy/03-migrate-db.sh` — first-time schema creation.

Day-to-day iteration:
```
./scripts/deploy/04-build-and-push.sh   # build and push image
./scripts/deploy/05-deploy-services.sh  # rolling restart
./scripts/deploy/06-deploy-frontend.sh  # only if frontend changed
./scripts/deploy/07-smoke-test.sh       # verify
```

Or just `./scripts/deploy/deploy-all.sh` for end-to-end.

## CodeBuild → ECR

`buildspec.yml` at the project root drives CodeBuild. It runs `docker build` once per service (same Dockerfile at the root, `SERVICE_NAME` build arg selects which `services/<dir>/` to install), tags with `{env}-{git_short_sha}` and `{env}-latest`, pushes to ECR.

**Base image:** `public.ecr.aws/docker/library/python:3.12-slim-bookworm`. Declared in the root `Dockerfile`. Use the ECR Public Gallery base, not Docker Hub — Docker Hub rate-limits in CodeBuild.

**Requirements bundle:** Phase-5 commit `0d6e58a` added `requirements.txt` to the bundled zip so AgentCore installs deps before cold start.

## ALB routing

Source of truth: `infra/cdk/config/services.ts`. See [02-architecture.md](02-architecture.md) "Infrastructure" and "ALB routing quirk" for detail. When you change a route:
1. Update `pathPatterns` in `services.ts`.
2. `cdk deploy a2tw-{env}-ecs-stack`.
3. Verify with `07-smoke-test.sh`.

## Rollback

There is no "one-click rollback." To revert:

1. Find the previous image tag: `aws ecr describe-images --repository-name a2tw-{service} --query 'imageDetails[*].imageTags' | sort`.
2. `aws ecs update-service --cluster a2tw-dev --service {service} --task-definition <previous-task-def>`.
3. ECS rolling-restart replaces the running tasks with the previous image.

For database rollback: there is none. Write a forward migration that reverses the change (see [03-data-model.md](03-data-model.md) migration policy).

## Environments

| Env | Purpose | Who deploys |
|-----|---------|-------------|
| `dev` | Primary development env, live on ALB + CloudFront. Phase-level experimentation. | Any engineer via `./scripts/deploy/deploy-all.sh dev`. |
| `staging` | Pre-prod for customer demos. | Gate is PR-merged-to-main + manual run. |
| `prod` | Not yet provisioned. | TBD. |

Environment variables are derived from `ENV_NAME` inside the scripts (`_lib.sh`). CDK stack names include the env: `a2tw-{env}-ecs-stack`, `a2tw-{env}-database-stack`, etc.

## AWS defaults

- `AWS_REGION=us-east-1` — always.
- `AWS_PROFILE` — do **not** set. Use the default profile. (Global memory pinned to this — `feedback_aws_env.md`.)
- IAM role names in prod must not match any `IsengardAuditorRole-DO-NOT-DELETE` patterns (see global CLAUDE.md for Amazon-internal guardrails).

## Secrets

Managed by AWS Secrets Manager. Naming convention: `a2tw/{env}/{service}/{secret-name}`. Services read at startup through `a2tw_common/config.py`; hot-reload is not supported — redeploy the service to pick up a new secret value.

## Local development parity

`docker compose up -d` boots Postgres + Redis + LocalStack. Then:

```
psql -f scripts/init-schemas.sql
psql -f scripts/seed-demo-data.sql
make install-local    # editable installs of a2tw_common, a2tw_dal, a2tw_runtime
make run-identity     # one service at a time
```

Frontend:
```
cd frontend && pnpm install && pnpm dev
```

Both portals share an `api-client` workspace — changes rebuild on save.

**What local dev doesn't cover:**
- Real Bedrock. Local dev uses stubbed Bedrock responses (see `services/system_generator/app/services/bedrock_client.py` fallback branches).
- Real AgentCore. There is no local emulator. Deployment testing requires `dev` env.
- ECS-level health checks. Local services don't have an ALB in front of them.

## Observability surfaces

### CloudWatch

- Log groups: `/aws/ecs/a2tw-{env}-{service}` — JSON lines, filterable by `level`, `request_id`, `user_id`.
- Metrics: custom metrics under namespace `A2TW/{service}`.
- Dashboards: `a2tw-{env}-overview` — aggregate service-health tiles. Provisioned by `monitoring-stack.ts`.

### AgentCore metrics

Pulled by observability service from AgentCore's Evaluations and Runtime APIs. Shown on the user-portal's Monitoring page per-deployment.

### Smoke test

`07-smoke-test.sh` hits `/health` on every service through CloudFront. A fresh deploy should pass this within ~60 s of `05-deploy-services.sh` returning.

## Runbook snippets

### "My deploy succeeded but the service is running old code"

Container digest mismatch. Check:

```
aws ecr describe-images --repository-name a2tw-{service} \
  --image-ids imageTag={env}-latest \
  --query 'imageDetails[0].imageDigest'
aws ecs describe-tasks --cluster a2tw-{env} --tasks <task-arn> \
  --query 'tasks[0].containers[0].imageDigest'
```

If the running task's digest ≠ `{env}-latest`'s digest, the ECS rolling restart raced the ECR push. Re-run `05-deploy-services.sh`. (Memory: `feedback_codebuild_push_race.md`.)

### "CodeBuild failed reading source"

CodeBuild reads `source/latest.zip`, not `source.zip` at the bucket root. If you're debugging via the console or a custom script, use the correct key. (Memory: `feedback_s3_source_path.md`.) Also: our `deploy-dev.sh` once passed the git SHA as `--source-version`, which is wrong when the source is S3 — that flag is for CodeCommit/GitHub. Skip it. (Memory: `project_codebuild_quirk.md`.)

### "My new route 404s from the wrong service"

ALB listener rule priority. Check `infra/cdk/config/services.ts` — a lower-priority catch-all (most often identity's `/admin*` or `/dept*`) is shadowing your route. Move your route's parent service to a higher priority or narrow the catch-all.

### "The deploy from a worktree failed"

**Don't deploy from a worktree or feature branch.** Merge to main first. (Memory: `feedback_deploy_main_only.md`.) The deploy scripts use `git archive HEAD` — on a worktree they will archive a commit that isn't on main, and debugging "why does prod disagree with main" is painful.

### "Pre-commit or deploy SSH prompt"

SSH agent loses the identity during long sessions. Run `! ssh-add` to re-add. (Memory: `reference_ssh_key.md`.)

## The deploy flow that works

From memory `feedback_deploy_flow.md`: "Full pipeline without pausing: commit → push → S3 → CodeBuild → ECS deploy → verify." Everything goes through `scripts/deploy/deploy-all.sh` from `main`. No side-paths.

## Where to look next

- If the deployed agents themselves won't start, that's the AgentCore side — see [features/agentcore-build-pipeline.md](features/agentcore-build-pipeline.md).
- If you're debugging a specific feature flow, pick the matching doc from [features/README.md](features/README.md).
- For Isengard-account-specific safety rules (what *not* to run against Amazon-internal accounts), see the user-level guardrails in the global CLAUDE.md.
