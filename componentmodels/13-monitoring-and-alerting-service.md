# Component Model: Monitoring & Alerting Service

## 1. Overview

Collects, aggregates, and serves real-time metrics for all platform resources. Evaluates alert rules and triggers notifications when thresholds are breached. Provides the data layer for the user dashboard and admin usage analytics.

## 2. Mapped User Stories

- **EP-09**: US-0901 (status dashboard), US-0902 (system runtime monitoring), US-0903 (real-time alerts), US-0904 (AWS resource status)

## 3. Responsibilities

1. **Metric Ingestion**: receive metrics from all services via EventBridge and CloudWatch.
2. **Metric Aggregation**: compute rollups (1m, 5m, 1h, 1d) for dashboards and trend charts.
3. **Alert Evaluation**: continuously evaluate user-defined alert rules against incoming metrics.
4. **Alert Lifecycle**: create, acknowledge, silence, resolve alerts.
5. **Dashboard Data API**: serve pre-aggregated data for real-time dashboards.
6. **Health Scoring**: compute per-system health scores from error rate, latency, throughput.

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| Metric Storage | Amazon CloudWatch (raw metrics) + DynamoDB (aggregated for dashboards) |
| Real-time Push | EventBridge → BFF WebSocket |
| Cache | ElastiCache Redis — latest dashboard snapshots |
| Alert Engine | Custom rule evaluator (runs on metric ingestion) |

## 5. API Surface

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/monitoring/dashboard | User resource status overview | US-0901 |
| GET | /api/v1/monitoring/systems/:id | System runtime metrics | US-0902 |
| GET | /api/v1/monitoring/systems/:id/trace/:traceId | Call chain trace | US-0902 |
| GET | /api/v1/monitoring/aws-resources | AWS resource status | US-0904 |
| GET | /api/v1/monitoring/alerts | List alerts (active + history) | US-0903 |
| PUT | /api/v1/monitoring/alerts/:id | Acknowledge/silence alert | US-0903 |

### Internal APIs

| Method | Description | Callers |
|--------|-------------|---------|
| `IngestMetric(source, metric, value, dimensions)` | Push metric data point | All services (via EventBridge) |
| `RegisterSystem(deploymentId, alertRules)` | Register deployed system for monitoring | Deployment Service |
| `UnregisterSystem(deploymentId)` | Stop monitoring | Deployment Service |

## 6. Metric Categories

| Category | Metrics | Source |
|----------|---------|--------|
| System Health | status, error_rate, uptime | Deployment Runtime |
| Performance | avg_latency, p95_latency, p99_latency, throughput_rpm | Deployment Runtime |
| Token Usage | input_tokens, output_tokens, total_tokens (by agent, by model) | Deployment Runtime, Bedrock |
| Cost | estimated_cost_usd (by day, by system) | Computed from token usage |
| AWS Resources | credential_status, s3_usage, bedrock_invocations | Credential Service (periodic) |
| Agent Status | agent_status, mob_status | Agent/MOB services |

## 7. Alert Rule Evaluation

```
On metric ingestion:
  → Fetch active alert rules for metric's dimensions (Redis cache)
  → For each rule:
      if metric_value [operator] threshold:
        → Check silence window
        → Check de-duplication (same alert in last N minutes?)
        → If new alert:
            → Write alert record to DynamoDB
            → EventBridge: AlertTriggered
                → Notification Service (email, webhook, in-app)
                → BFF WebSocket (real-time UI update)
```

## 8. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `AlertTriggered` | Threshold breached | Notification, BFF, Admin & Governance |
| `AlertResolved` | Metric returns to normal | Notification, BFF |
| `HealthScoreChanged` | System health degradation/recovery | BFF (dashboard) |

## 9. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 1 vCPU / 2GB |
| Min / Max tasks | 2 / 8 |
