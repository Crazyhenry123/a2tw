# Language Selection Decision

**Decision**: D-015 — Python-primary with two surgical exceptions
**Date**: 2026-04-11
**Status**: Approved

---

## Decision

**Phase 1 (Launch)**: All 9 backend services in **Python 3.12 / FastAPI**. BFF in **TypeScript/Node.js**. CDK + Frontend in **TypeScript/React**.

**Phase 3 (Conditional)**: Extract Guardrail evaluation engine into **Go** gRPC microservice — only if evaluation volume exceeds 1,000 req/s or p99 > 50ms.

**Two language runtimes at launch**: Python + TypeScript. No polyglot overhead.

---

## Service-by-Service Assignment

| # | Service | Language | CPU Profile | p99 Target | Rationale |
|---|---------|----------|------------|------------|-----------|
| 1 | BFF | TypeScript/Node.js | I/O-bound | <100ms | Best WebSocket/SSE runtime; already chosen |
| 2 | Identity & Access | Python/FastAPI | I/O-bound | <10ms cached | Shared DAL, Redis cache-aside, gRPC via grpcio |
| 3 | Credential & Resource | Python/FastAPI | Bursty I/O | <500ms | Deep boto3 dependency (STS, IAM, Secrets Manager) |
| 4 | Core Domain | Python/FastAPI | I/O-bound | <200ms | Heaviest SQLAlchemy user (4 schemas, JSONB queries) |
| 5 | System Generator | Python/FastAPI | I/O-bound (LLM) | <5min | Bedrock Converse API; latency is 100% LLM-dominated |
| 6 | Deployment & Runtime | Python/FastAPI | I/O-bound | <30s | Step Functions, SQS, AgentCore orchestration |
| 7 | Guardrail | Python/FastAPI | Mixed | <50ms cached | Management plane stays Python; evaluation hot path to Go in Phase 3 |
| 8 | Observability | Python/FastAPI | I/O-bound | <1s | CloudWatch/EventBridge consumers; non-user-facing |
| 9 | Audit & Governance | Python/FastAPI | Batch I/O | <2s | DynamoDB append, Athena queries; admin-facing |
| — | CDK Infrastructure | TypeScript | — | — | Standard for AWS CDK |
| — | User Portal | TypeScript/React | — | — | Already chosen |
| — | Admin Portal | TypeScript/React | — | — | Already chosen |

---

## Why Python-Primary

### Quantitative Arguments

1. **DAL investment**: 28 Python files with async SQLAlchemy 2.0, Unit of Work, cached repositories, 4-store connection pooling. Rewriting in another language = 6-8 weeks with zero user-facing benefit.

2. **I/O-bound reality**: 7 of 9 services are I/O-bound. Python async is within 10% of Node.js and 20% of Go for I/O workloads. The bottleneck is Aurora/Redis/Bedrock latency, not framework overhead.

3. **boto3 maturity**: Most mature AWS SDK. Bedrock Converse API, AgentCore integration, Step Functions — all best-supported in Python. No equivalent depth in Go or TypeScript.

4. **Hiring**: Python + FastAPI is the most common AI platform stack globally. Faster to hire than Go or Rust engineers.

### What Was Ruled Out

| Language | Verdict | Reason |
|----------|---------|--------|
| TypeScript (for backend) | No | Would lose SQLAlchemy (strongest async ORM); gain nothing for I/O-bound services |
| Go (at launch) | No | Third language runtime adds CI/CD, Docker, on-call complexity. Not justified when Python meets every p99 target |
| Rust | No | Steep learning curve, slow velocity, small hiring pool. Marginal benefit over Go |
| Java/Kotlin | No | JVM 3-8s cold start on Fargate, 512MB minimum heap vs Python 256MB. Ecosystem advantages don't outweigh operational cost |

---

## Phase 3: Go for Guardrail Hot Path

**Trigger**: Guardrail evaluation volume > 1,000 req/s OR p99 > 50ms

**Scope**: Only the evaluation engine (regex, PII detection, injection scoring). The management plane (CRUD, Cedar policy translation, templates) stays Python.

**Implementation**: Go gRPC server, callable from the Python management plane. Separate Docker image, separate CI pipeline.

**Expected outcome**: <20ms p99 for cached local rules (vs ~80ms in Python).

---

## The 90% Rule

Python gets 90% of the performance ceiling for 100% of services at launch, with 50% of the operational complexity of a polyglot approach. The remaining 10% is addressable with a single, targeted Go extraction in Phase 3 — if and only if production metrics justify it.
