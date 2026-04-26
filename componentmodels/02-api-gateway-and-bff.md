# Component Model: API Gateway & BFF

## 1. Overview

The edge layer consists of **Amazon API Gateway** (HTTP API type) for REST routing, authentication, and rate limiting, plus a lightweight **Backend-for-Frontend (BFF) Service** that handles response aggregation, WebSocket connections, and SSE streaming.

## 2. API Gateway

### 2.1 Responsibility

- Single entry point for all client requests (User Portal + Admin Portal).
- JWT validation via Cognito authorizer.
- Request routing to downstream services.
- Rate limiting and throttling.
- Request/response transformation and validation.
- WAF integration for DDoS protection and IP filtering.

### 2.2 Configuration

| Setting | Value |
|---------|-------|
| Type | HTTP API (lower latency, lower cost than REST API) |
| Auth | Cognito JWT Authorizer |
| Throttle (default) | 1000 req/s per user, 10000 req/s global |
| Payload limit | 10 MB |
| Timeout | 29s (API GW max) |
| CORS | Allowed origins: portal domains only |
| Stages | dev / staging / prod |

### 2.3 Route Groups

```
/api/v1
├── /auth/*                     → Identity & Access Service
├── /profile/*                  → Identity & Access Service
├── /credentials/*              → Credential & Resource Service
├── /resources/*                → Credential & Resource Service
├── /agents/*                   → Agent Management Service
├── /skills/*                   → Skill Registry Service
├── /mobs/*                     → MOB Orchestration Service
├── /workspaces/*               → Workspace Service
├── /generator/*                → System Generator Service
├── /deployments/*              → Deployment & Runtime Service
├── /guardrails/*               → Guardrail Service
├── /knowledge-bases/*          → Knowledge Base Service
├── /monitoring/*               → Monitoring & Alerting Service
├── /logs/*                     → Logging & Tracing Service
├── /notifications/*            → Notification Service
├── /copilot/*                  → Platform Copilot Service
├── /cost/*                     → Cost Intelligence & Metering Service
├── /admin/*                    → Admin & Governance Service
└── /ws                         → BFF Service (WebSocket upgrade)
```

### 2.4 Authorization Layers

```
Request → WAF (IP/geo filtering)
    → API Gateway (JWT validation, scope check)
        → BFF/Service (RBAC policy enforcement via Identity Service)
```

- **API Gateway**: validates the JWT token is present, not expired, and issued by our Cognito User Pool. Extracts `sub`, `groups`, and custom claims.
- **Service layer**: calls Identity & Access Service to enforce fine-grained RBAC (e.g., "does this user own this workspace?").

## 3. BFF Service

### 3.1 Responsibility

- Aggregate multi-service responses for complex UI views (e.g., Workspace overview panel needs data from Workspace + MOB + Monitoring + Deployment services).
- Manage persistent WebSocket connections for real-time updates.
- Stream SSE for system generation progress.
- Transform backend data shapes into frontend-optimized payloads.

### 3.2 Technology Stack

| Layer | Technology | Rationale |
|-------|-----------|-----------|
| Runtime | Node.js 20 (TypeScript) | Excellent WebSocket/SSE support, fast I/O |
| Framework | Fastify | High-performance HTTP, native WebSocket plugin |
| WebSocket | @fastify/websocket | Lightweight WS handling |
| HTTP Client | undici | Fast service-to-service HTTP |

### 3.3 WebSocket Channels

| Channel | Purpose | Source |
|---------|---------|--------|
| `dashboard:{userId}` | Real-time resource status updates | Monitoring Service via EventBridge |
| `generation:{generationId}` | System generation progress + log streaming | System Generator Service |
| `deploy:{deploymentId}` | Build/deploy pipeline progress | Deployment Service |
| `alerts:{userId}` | Real-time alert notifications | Monitoring Service |
| `logs:{systemId}` | Live log tail | Logging Service |
| `copilot:{sessionId}` | Copilot response streaming + context deltas | Platform Copilot Service |

### 3.4 Aggregation Endpoints

| Endpoint | Aggregates From | Use Case |
|----------|----------------|----------|
| `GET /api/v1/bff/workspace-overview/:id` | Workspace + MOB + Monitoring + Deployment | US-0505 overview panel |
| `GET /api/v1/bff/dashboard` | Credential + Agent + MOB + Deployment + Monitoring | US-0901 user dashboard |
| `GET /api/v1/bff/admin-dashboard` | Admin + Monitoring + Identity | US-1301 admin overview |

### 3.5 Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 0.5 vCPU / 1GB (auto-scales to 4 tasks) |
| Health check | `GET /health` |
| Connection limit | 10,000 concurrent WebSocket connections per task |

## 4. API Versioning Strategy

- URL-path versioning: `/api/v1/...`
- Breaking changes increment the version. Non-breaking additions (new fields, new endpoints) stay within the current version.
- Deprecated versions maintained for 6 months with `Sunset` header.

## 5. Error Response Format

All services use a standardized error envelope:

```json
{
  "error": {
    "code": "AGENT_NOT_FOUND",
    "message": "Agent with ID abc-123 does not exist.",
    "requestId": "req-xyz-789",
    "timestamp": "2026-04-11T10:30:00Z",
    "details": {}
  }
}
```

HTTP status codes follow REST conventions: 400 (validation), 401 (unauthenticated), 403 (unauthorized), 404 (not found), 409 (conflict), 429 (rate limited), 500 (internal).
