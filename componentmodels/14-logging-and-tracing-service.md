# Component Model: Logging & Tracing Service

## 1. Overview

Centralized logging and distributed tracing service. Ingests structured logs from all services and deployed AI systems, provides search/filter/tail capabilities, and correlates logs across Agent call chains via Trace IDs.

## 2. Mapped User Stories

- **EP-10**: US-1001 (production process logs), US-1002 (runtime log viewing), US-1003 (error aggregation + troubleshooting), US-1004 (log access control)

## 3. Responsibilities

1. **Log Ingestion**: receive structured JSON logs from all services and deployed AI systems.
2. **Log Storage**: store in CloudWatch Logs with archival to S3; index in OpenSearch for search.
3. **Distributed Tracing**: correlate all logs for a single request/task via Trace ID (X-Ray integration).
4. **Search & Filter**: full-text search by time range, log level, keyword, Trace ID, Agent ID.
5. **Live Tail**: stream logs in real-time for a specific system/agent.
6. **Error Aggregation**: group errors by type, Agent, and time; compute frequency statistics.
7. **Troubleshooting Suggestions**: match error patterns against known-issue database and suggest fixes.
8. **Access Control**: enforce that users only see logs for their own resources; auto-mask PII.
9. **Export**: export filtered logs as JSON/CSV.

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| Log Ingestion | CloudWatch Logs (firehose) + Kinesis Data Firehose → OpenSearch (when enabled) |
| Log Storage | CloudWatch Logs (hot, 30 days) → S3 (archive, configurable retention) |
| Search & Analytics | CloudWatch Logs Insights (default) / Amazon OpenSearch Serverless (optional, OFF at launch — adds ~$700/mo minimum) |
| Tracing | AWS X-Ray |
| Live Tail | CloudWatch Logs live tail API → SSE via BFF |
| Cache | ElastiCache Redis — error aggregation rollups |

## 5. API Surface

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/logs/search | Search logs (time, level, keyword, traceId) | US-1002 |
| GET | /api/v1/logs/tail/:systemId | SSE stream for live log tail | US-1002 |
| GET | /api/v1/logs/trace/:traceId | Get all logs for a trace | US-1002 |
| GET | /api/v1/logs/errors | Aggregated error view | US-1003 |
| GET | /api/v1/logs/errors/:errorId/suggestion | Get troubleshooting suggestion | US-1003 |
| POST | /api/v1/logs/export | Export filtered logs | US-1003 |
| GET | /api/v1/logs/production/:resourceId | Production process logs | US-1001 |

## 6. Log Schema (Structured JSON)

```json
{
  "timestamp": "2026-04-11T10:30:00.123Z",
  "level": "ERROR",
  "service": "deployment-runtime",
  "trace_id": "1-abc-def",
  "span_id": "span-123",
  "user_id": "user-456",
  "resource_type": "ai_system",
  "resource_id": "sys-789",
  "agent_id": "agent-012",
  "operation": "tool_invocation",
  "message": "Tool 'web_search' failed: timeout after 30s",
  "input": { "query": "..." },
  "output": null,
  "error": { "code": "TOOL_TIMEOUT", "stack": "..." },
  "duration_ms": 30000,
  "metadata": {}
}
```

## 7. Error Aggregation Pipeline

```
Logs with level=ERROR
    → Kinesis → Lambda (error classifier)
        → Classify by error_code + service + agent_id
        → Increment counters in Redis (sliding window: 1h, 24h, 7d)
        → Match against known-issue patterns DB
        → If high-frequency: emit HighFrequencyError event
            → Monitoring & Alerting Service
```

### Known-Issue Pattern Database

Pre-seeded with common patterns:

| Pattern | Suggestion |
|---------|-----------|
| `TOOL_TIMEOUT` | Increase tool timeout in Harness settings; check tool endpoint health |
| `MODEL_THROTTLED` | Reduce request rate or upgrade Bedrock provisioned throughput |
| `PERMISSION_DENIED` | Check Agent's resource whitelist in Harness/Guardrail config |
| `KNOWLEDGE_BASE_EMPTY` | Verify KB indexing status; trigger re-index |

## 8. PII Masking

Before logs are served to users, a PII masking layer runs:
- Regex patterns for email, phone, SSN, credit card numbers.
- Named entity recognition for names/addresses (optional, via Comprehend).
- Masked fields show `[REDACTED]` in API responses.
- Raw logs in CloudWatch/S3 retain PII for admin forensics (access-controlled).

## 9. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `HighFrequencyError` | Error rate spike | Monitoring & Alerting |

## 10.5 Query Engine Toggle

The log search backend is configurable via an admin toggle, similar to the Audit Platform's batch/real-time mode switch.

| Mode | Engine | Cost | When to Use |
|------|--------|------|-------------|
| **Standard (default)** | CloudWatch Logs Insights | Included in CloudWatch pricing | Sufficient for <1,000 users. Supports time-range queries, keyword search, Trace ID lookup, and JSON field filtering. All launch log search goes through CloudWatch Logs Insights API. |
| **Advanced (opt-in)** | Amazon OpenSearch Serverless | ~$700/month minimum (2 OCU base) | Enable when full-text search across all fields, custom Kibana dashboards, or sub-second search over large time ranges is required. |

**Toggle behavior:**
- Default: OpenSearch is OFF. Kinesis Data Firehose delivery stream to OpenSearch is not provisioned.
- When enabled: CDK deploys the OpenSearch Serverless collection and Firehose delivery stream. Existing logs in CloudWatch remain searchable; new logs are dual-written to both CloudWatch and OpenSearch.
- When disabled: Firehose stream is paused, OpenSearch collection is deleted to stop incurring OCU charges. Search falls back to CloudWatch Logs Insights.

## 10. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 0.5 vCPU / 1GB (search proxy); ingestion via managed services |
| Min / Max tasks | 2 / 4 |
| OpenSearch | OFF at launch (see Section 10.5); Serverless when enabled (auto-scales with query volume) |
