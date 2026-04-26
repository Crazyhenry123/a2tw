# Component Model: Centralized Audit Platform

## 1. Overview

Enterprise-grade centralized audit platform that captures, correlates, stores, and surfaces **all user behavior and system behavior** across the entire platform. Every API call, configuration change, agent action, tool invocation, LLM interaction, policy decision, and data access is recorded in a single, tamper-proof audit data lake. Security administrators can reconstruct complete sessions, investigate incidents, run compliance reports, and detect behavioral anomalies — all from a unified console.

This is not a simple event log. It is the **single source of truth** for "who did what, when, where, and why" across both the user-to-platform plane and the agent-to-tool plane.

## 2. Mapped User Stories

Cross-cutting — audit requirements appear in virtually every epic:
- US-0202 (credential access logging), US-1004 (log access control), US-1104 (permission audit), US-1203 (compliance review records), US-1501 (security scan results), US-1504 (compliance scoring inputs), and acceptance criteria across all stories requiring audit trails.

## 3. The Audit Gap in Traditional Designs

| Event Category | Before (Basic Audit Service) | Now (Centralized Platform) |
|---------------|-------------------------------|---------------------------|
| Config changes (CRUD) | EventBridge events only | Full before/after diff with request context |
| API access patterns | Not captured | Every API Gateway request logged |
| Authentication events | Not captured | Login, logout, failed attempts, token refresh |
| Agent runtime behavior | Not captured | Every tool call, LLM invocation, inter-agent message |
| LLM prompts & responses | Not captured | Full model invocation log (with optional redaction) |
| Policy decisions | Not captured | Every Cedar permit/deny with rule trace |
| Data access | Not captured | S3 reads, DB queries tied back to user/agent |
| Copilot interactions | Not captured | All Copilot conversations and actions |
| UI navigation | Not captured | Page views and session reconstruction |

## 4. Event Source Architecture

```
┌────────────────────────────────────────────────────────────────────┐
│                     EVENT SOURCES (6 categories)                    │
│                                                                    │
│  ┌──────────────────┐  ┌──────────────────┐  ┌─────────────────┐  │
│  │ 1. API Gateway   │  │ 2. Platform      │  │ 3. AgentCore    │  │
│  │    Access Logs    │  │    EventBridge   │  │    CloudTrail   │  │
│  │                   │  │                  │  │                 │  │
│  │ Every HTTP req:   │  │ All domain       │  │ Gateway tool    │  │
│  │ - method, path    │  │ events:          │  │ invocations,    │  │
│  │ - user identity   │  │ - CRUD actions   │  │ Policy permit/  │  │
│  │ - status code     │  │ - state changes  │  │ deny decisions, │  │
│  │ - latency         │  │ - violations     │  │ Identity token  │  │
│  │ - IP, user-agent  │  │ - approvals      │  │ issuance        │  │
│  │ - request ID      │  │ - deployments    │  │                 │  │
│  └────────┬─────────┘  └────────┬─────────┘  └───────┬─────────┘  │
│           │                     │                     │            │
│  ┌──────────────────┐  ┌──────────────────┐  ┌─────────────────┐  │
│  │ 4. Cognito       │  │ 5. Bedrock       │  │ 6. Application  │  │
│  │    Auth Events    │  │    Model Logs    │  │    Telemetry    │  │
│  │                   │  │                  │  │                 │  │
│  │ Login, logout,    │  │ Every LLM call:  │  │ Copilot actions │  │
│  │ failed auth,      │  │ - model ID       │  │ Copilot convos  │  │
│  │ MFA challenges,   │  │ - input tokens   │  │ Page navigation │  │
│  │ token refresh,    │  │ - output tokens  │  │ Session events  │  │
│  │ password change   │  │ - latency        │  │ Export actions  │  │
│  │                   │  │ - guardrail hits │  │                 │  │
│  └────────┬─────────┘  └────────┬─────────┘  └───────┬─────────┘  │
└───────────┼──────────────────────┼─────────────────────┼───────────┘
            │                      │                     │
            ▼                      ▼                     ▼
┌────────────────────────────────────────────────────────────────────┐
│                    INGESTION PIPELINE                               │
│                                                                    │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │              Amazon Kinesis Data Firehose                     │  │
│  │                                                              │  │
│  │  Sources → Firehose streams (one per category):              │  │
│  │  ├── api-access-stream                                       │  │
│  │  ├── platform-events-stream                                  │  │
│  │  ├── agentcore-trail-stream                                  │  │
│  │  ├── auth-events-stream                                      │  │
│  │  ├── model-invocation-stream                                 │  │
│  │  └── app-telemetry-stream                                    │  │
│  │                                                              │  │
│  │  Inline transformations (Lambda):                            │  │
│  │  ├── Normalize to Unified Audit Schema                       │  │
│  │  ├── Enrich: resolve user ID → name/dept, agent ID → name   │  │
│  │  ├── Classify: severity, compliance_controls[]               │  │
│  │  ├── Redact: PII masking for non-admin consumers             │  │
│  │  └── Hash: SHA-256 integrity hash per record                 │  │
│  └──────────────────────────┬───────────────────────────────────┘  │
│                             │                                      │
│                             ▼                                      │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │                   Dual Write Targets                          │  │
│  │                                                              │  │
│  │  ┌────────────────────┐    ┌──────────────────────────────┐  │  │
│  │  │ S3 Audit Data Lake │    │ OpenSearch (hot query store)  │  │  │
│  │  │ (source of truth)  │    │ (90-day rolling window)       │  │  │
│  │  │                    │    │                               │  │  │
│  │  │ Partitioned:       │    │ Real-time search, correlation │  │  │
│  │  │ /year/month/day/   │    │ Dashboard aggregations        │  │  │
│  │  │  source/hour/      │    │ Investigation queries         │  │  │
│  │  │                    │    │                               │  │  │
│  │  │ Parquet format     │    │ Index per event category      │  │  │
│  │  │ S3 Object Lock     │    │                               │  │  │
│  │  │ (WORM compliance)  │    │                               │  │  │
│  │  └────────────────────┘    └──────────────────────────────┘  │  │
│  └──────────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────────┘
```

## 5. Unified Audit Record Schema

Every event from every source is normalized to a single schema:

```json
{
  "audit_id": "aud-uuid-001",
  "timestamp": "2026-04-11T10:30:00.123Z",
  "integrity_hash": "sha256:abc123...",

  "actor": {
    "type": "user | agent | system | admin",
    "id": "user-uuid or agent-uuid or 'system'",
    "name": "Jane Smith",
    "department": "Data Engineering",
    "role": "user",
    "ip_address": "10.0.10.5",
    "user_agent": "Mozilla/5.0...",
    "session_id": "sess-uuid",
    "workload_identity_id": null
  },

  "action": {
    "category": "api_call | config_change | auth_event | tool_invocation | llm_call | policy_decision | data_access | copilot_action | navigation",
    "operation": "agent.create",
    "method": "POST",
    "path": "/api/v1/agents",
    "status": "success | failure | denied",
    "status_code": 201,
    "duration_ms": 245
  },

  "resource": {
    "type": "agent | mob | workspace | skill | credential | guardrail | deployment | knowledge_base",
    "id": "agent-uuid-002",
    "name": "DataBot",
    "owner_id": "user-uuid-001",
    "workspace_id": "ws-uuid-001"
  },

  "detail": {
    "before": { },
    "after": { },
    "params": { },
    "response_summary": "Agent created successfully"
  },

  "context": {
    "request_id": "req-uuid",
    "trace_id": "1-abc-def",
    "source_service": "agent-management",
    "source_category": "platform_event",
    "triggered_by": "user_action | copilot_action | system_schedule | agent_runtime"
  },

  "compliance": {
    "controls": ["SOC2-CC6.1", "ISO27001-A.12.4.1"],
    "data_classification": "internal",
    "pii_detected": false,
    "risk_level": "low | medium | high | critical"
  }
}
```

### Event Category Details

#### 1. API Access (every HTTP request)
```json
{
  "action.category": "api_call",
  "action.operation": "GET /api/v1/agents",
  "action.status_code": 200,
  "detail.query_params": { "status": "ready" },
  "detail.response_count": 7
}
```

#### 2. Configuration Changes (CRUD on platform resources)
```json
{
  "action.category": "config_change",
  "action.operation": "agent.update.harness",
  "detail.before": { "timeout": { "step_timeout_ms": 30000 } },
  "detail.after": { "timeout": { "step_timeout_ms": 60000 } },
  "context.triggered_by": "copilot_action"
}
```

#### 3. Authentication Events
```json
{
  "action.category": "auth_event",
  "action.operation": "login.success",
  "detail": { "auth_method": "SAML", "idp": "corporate-okta", "mfa_used": true }
}
```

#### 4. Agent Tool Invocations (from AgentCore)
```json
{
  "actor.type": "agent",
  "actor.id": "agent-uuid-001",
  "actor.workload_identity_id": "wid-123",
  "action.category": "tool_invocation",
  "action.operation": "tools/call",
  "resource.type": "tool",
  "resource.id": "sql_query",
  "detail.params": { "query": "SELECT count(*) FROM orders..." },
  "detail.response_summary": "Returned 1 row",
  "action.duration_ms": 1200
}
```

#### 5. LLM Model Invocations
```json
{
  "action.category": "llm_call",
  "action.operation": "bedrock.converse",
  "detail": {
    "model_id": "anthropic.claude-sonnet-4-6-v1",
    "input_tokens": 2450,
    "output_tokens": 890,
    "guardrail_triggered": false,
    "temperature": 0.7
  },
  "context.triggered_by": "agent_runtime"
}
```

#### 6. Policy Decisions (from AgentCore Policy)
```json
{
  "actor.type": "agent",
  "action.category": "policy_decision",
  "action.operation": "cedar.evaluate",
  "action.status": "denied",
  "detail": {
    "policy_id": "pol-uuid",
    "decision": "DENY",
    "rule_matched": "forbid(principal, action, resource) when { resource.toolName == 'delete_data' }",
    "requested_tool": "delete_data",
    "gateway_id": "gw-uuid"
  },
  "compliance.risk_level": "high"
}
```

#### 7. Copilot Actions
```json
{
  "action.category": "copilot_action",
  "action.operation": "copilot.execute_tool.create_mob",
  "detail": {
    "copilot_session_id": "cs-uuid",
    "user_confirmed": true,
    "tool_name": "create_mob",
    "tool_params": { "name": "Data Pipeline Team", "members": ["agent-001", "agent-002"] }
  },
  "context.triggered_by": "copilot_action"
}
```

## 6. Technology Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| Ingestion | Kinesis Data Firehose (6 streams) | Buffer, transform, deliver at scale |
| Transformation | Lambda (inline Firehose transform) | Normalize, enrich, classify, hash |
| Data Lake (source of truth) | S3 + Parquet + S3 Object Lock | Tamper-proof, cost-effective, Athena-queryable |
| Hot Query Store | OpenSearch Serverless | Real-time search, 90-day rolling window |
| Ad-hoc Analytics | Athena | SQL over full data lake history |
| Data Catalog | AWS Glue Data Catalog | Schema management, partition discovery |
| Visualization | OpenSearch Dashboards (embedded in Admin Portal) | Prebuilt audit dashboards |
| Anomaly Detection | Lambda + CloudWatch Anomaly Detection | Behavioral baselines and deviation alerts |
| Compliance Mapping | Custom Python service | Map events to compliance framework controls |
| API Layer | Python 3.12 / FastAPI | Query API for Admin Portal |
| Cache | ElastiCache Redis | Dashboard aggregation cache |

## 7. API Surface

### Public APIs (Admin Portal)

| Method | Path | Description |
|--------|------|-------------|
| GET | /api/v1/admin/audit/search | Search audit events (full-text + structured filters) |
| GET | /api/v1/admin/audit/events/:id | Get single event detail |
| GET | /api/v1/admin/audit/timeline/:userId | Reconstruct user session timeline |
| GET | /api/v1/admin/audit/timeline/agent/:agentId | Reconstruct agent activity timeline |
| GET | /api/v1/admin/audit/correlate/:traceId | Get all events correlated by trace ID |
| GET | /api/v1/admin/audit/stats | Aggregated audit statistics (event counts, top actors, etc.) |
| GET | /api/v1/admin/audit/compliance/report | Generate compliance report for a framework |
| GET | /api/v1/admin/audit/compliance/controls | List compliance controls with coverage status |
| GET | /api/v1/admin/audit/anomalies | List detected anomalies |
| PUT | /api/v1/admin/audit/anomalies/:id | Triage anomaly (acknowledge/investigate/dismiss) |
| POST | /api/v1/admin/audit/export | Export filtered audit data to S3 (async) |
| POST | /api/v1/admin/audit/retention | Configure retention policies |

### User-facing APIs (self-service, scoped to own resources)

| Method | Path | Description |
|--------|------|-------------|
| GET | /api/v1/audit/my-activity | Current user's activity history |
| GET | /api/v1/audit/resource/:type/:id | Audit trail for a specific resource the user owns |

## 8. Security Admin Console (Admin Portal)

### 8.1 Audit Dashboard

```
┌─────────────────────────────────────────────────────────────────┐
│  AUDIT PLATFORM                                       [Export]  │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌── Summary Cards ──────────────────────────────────────────┐  │
│  │ Events Today  │ Active Users │ Agent Actions │ Anomalies  │  │
│  │   124,562     │     47       │   89,201      │    3       │  │
│  └───────────────┴──────────────┴───────────────┴────────────┘  │
│                                                                 │
│  ┌── Event Volume Timeline (24h) ────────────────────────────┐  │
│  │  ▁▂▃▅▇█▇▅▃▂▁▁▂▃▄▅▆▇▇▆▅▄                                │  │
│  │  [api_call] [config_change] [tool_invocation] [llm_call]  │  │
│  └───────────────────────────────────────────────────────────┘  │
│                                                                 │
│  ┌── Top Actors ──────────┐  ┌── Recent High-Risk Events ────┐  │
│  │ 1. Jane Smith   12,340 │  │ ⚠ Policy DENY: delete_data   │  │
│  │ 2. DataBot      34,210 │  │ ⚠ Failed login: john@...      │  │
│  │ 3. CodeAssist   22,100 │  │ ⚠ Credential accessed off-hrs │  │
│  └────────────────────────┘  └────────────────────────────────┘  │
│                                                                 │
│  ┌── Search ─────────────────────────────────────────────────┐  │
│  │ [actor:jane.smith action:config_change time:last24h     ] │  │
│  │ [Search]  [Advanced Filters]  [Save Query]                │  │
│  └───────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

### 8.2 User Session Reconstruction

Security admin selects a user and time range → full chronological reconstruction:

```
Jane Smith — 2026-04-11 09:00 - 10:30
─────────────────────────────────────────────
09:01  LOGIN via SAML (corporate-okta), MFA: yes, IP: 10.0.10.5
09:02  PAGE /dashboard
09:03  API GET /api/v1/agents (viewed 7 agents)
09:05  PAGE /workspaces/ws-001/studio
09:06  COPILOT session started
09:07  COPILOT message: "Help me set up a team for monitoring"
09:08  COPILOT proposed: create_mob (Data Pipeline Team)
09:08  COPILOT user confirmed: yes
09:08  API POST /api/v1/mobs → created mob-003
09:10  API PUT /api/v1/mobs/mob-003/members → added agent-001, agent-002
09:15  API PUT /api/v1/mobs/mob-003/harness → configured harness
09:20  PAGE /workspaces/ws-001/studio/generate
09:21  API POST /api/v1/generator/sessions → generation started
09:22  LLM bedrock.converse (claude-opus) 4,200 in / 3,100 out
09:23  LLM bedrock.converse (claude-opus) 2,800 in / 2,400 out
09:25  PROPOSAL ready (proposal-uuid)
09:30  API POST /api/v1/generator/proposals/xxx/confirm
09:31  BUILD started (deploy-uuid)
09:32  AGENTCORE Gateway created (gw-uuid)
09:33  AGENTCORE Policy attached (4 Cedar policies)
09:35  AGENTCORE Runtime deployed
09:35  DEPLOYMENT succeeded → endpoint https://...
  └── Agent Runtime Activity (DataBot, within deployed system):
      09:36  TOOL_CALL sql_query → SELECT count(*) FROM pipeline_runs... (1.2s)
      09:36  POLICY PERMIT sql_query (rule: workspace-tool-whitelist)
      09:37  LLM bedrock.converse (claude-sonnet) 1,200 in / 800 out
      09:37  TOOL_CALL chart_generator → bar chart (0.8s)
      09:38  TOOL_CALL send_email → POLICY DENY (rule: sensitive-ops-approval)
```

### 8.3 Investigation Workbench

Pivot-based investigation flow:

```
Start from any entity → see all related events:

User "Jane Smith"
  ├── Auth history (logins, failures, sessions)
  ├── API activity (all requests)
  ├── Resources owned (agents, MOBs, workspaces)
  │   └── Click any resource → resource audit trail
  ├── Copilot interactions
  ├── Agent runtime activity (agents she owns)
  │   └── Click any agent → agent tool call history
  │       └── Click any tool call → policy decision + full detail
  └── Anomalies flagged

Agent "DataBot"
  ├── Creation and config change history
  ├── Tool invocations (all, with permit/deny)
  ├── LLM calls (token usage, guardrail hits)
  ├── Policy decisions (permit/deny breakdown)
  ├── Owning user → pivot to user
  └── Member of MOBs → pivot to MOB
```

### 8.4 Compliance Dashboard

```
┌─────────────────────────────────────────────────────────────────┐
│  COMPLIANCE REPORT — SOC2 Type II                    [Export PDF]│
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Overall Compliance Score: 94/100  ████████████████████░░       │
│                                                                 │
│  ┌── Control Coverage ──────────────────────────────────────┐   │
│  │ CC6.1 Logical Access        ██████████ 100%  ✓ 12 events│   │
│  │ CC6.2 Auth & Credentials    ████████░░  85%  ⚠ 3 gaps   │   │
│  │ CC6.3 Data Access Restrict  ██████████ 100%  ✓ 45 events│   │
│  │ CC7.1 System Monitoring     █████████░  92%  ✓ 89 events│   │
│  │ CC7.2 Incident Response     ████████░░  88%  ⚠ 1 gap    │   │
│  │ CC8.1 Change Management     ██████████ 100%  ✓ 67 events│   │
│  └──────────────────────────────────────────────────────────┘   │
│                                                                 │
│  Period: 2026-Q1  │  Evidence: 24,512 audit records             │
│  Gaps requiring attention: [View 4 items]                       │
└─────────────────────────────────────────────────────────────────┘
```

## 9. Compliance Framework Mapping

Audit events are auto-tagged with compliance control IDs:

| Framework | Controls Mapped | Evidence From |
|-----------|----------------|---------------|
| **SOC2** | CC6 (Access), CC7 (Monitoring), CC8 (Change Mgmt) | Auth events, API access, config changes, policy decisions |
| **ISO 27001** | A.9 (Access Control), A.12 (Operations Security), A.14 (System Acquisition) | All event categories |
| **GDPR Art. 30** | Records of Processing Activities | LLM calls with user data, data access events |
| **Enterprise Policy** | Custom controls (configurable) | Any event category |

### 9.1 AWS Audit Manager Integration

For standard compliance frameworks (SOC2, ISO 27001), integrate **AWS Audit Manager** rather than building custom compliance mapping logic from scratch.

| Aspect | Approach |
|--------|----------|
| **Standard frameworks (SOC2, ISO 27001)** | Use AWS Audit Manager — it automatically collects evidence from CloudTrail, AWS Config, and Security Hub, and maps it to pre-built control definitions that AWS maintains and updates as frameworks evolve. |
| **Custom audit records** | Our S3 audit data lake records (platform events, agent tool invocations, LLM calls, etc.) are linked as **additional evidence sources** in Audit Manager via custom assessment reports, extending coverage beyond what AWS-native sources capture. |
| **Enterprise-specific controls** | The custom compliance mapping described above (section 9 control mapping) is reserved for **enterprise-specific controls** that Audit Manager does not cover — e.g., organization-specific AI usage policies, department-level data classification rules. |

**Benefits**:
- Reduces build effort — no need to maintain control-to-evidence mapping for standard frameworks; AWS keeps them current.
- Evidence collection is automated for AWS-native services (IAM, S3, CloudTrail, Config).
- Audit Manager generates assessment reports compatible with external auditor expectations.

**Phased rollout**:
- **Phase 1**: Use Audit Manager for SOC2 and ISO 27001 assessments. Link our S3 audit data lake as a custom evidence source.
- **Phase 3**: Add custom enterprise control mapping for organization-specific compliance requirements that extend beyond standard frameworks.

### Control Mapping Example

```yaml
control: "SOC2-CC6.1"
name: "Logical and Physical Access Controls"
evidence_query:
  categories: [auth_event, api_call, policy_decision]
  requirements:
    - "All access authenticated" → auth_event.operation matches login.*
    - "Failed access logged" → auth_event.operation matches login.failure
    - "Access revoked timely" → config_change.operation matches role.change
    - "Least privilege enforced" → policy_decision.decision == DENY exists
  threshold: "100% of access events have authenticated actor"
```

## 10. Anomaly Detection

### 10.1 Behavioral Baselines

The platform builds per-user and per-agent behavioral baselines:

| Baseline | Metrics | Alert Threshold |
|----------|---------|----------------|
| User login pattern | Usual hours, locations, devices | Login outside normal hours/location |
| User API volume | Average requests/hour per user | >3x normal volume in 1 hour |
| Agent tool usage | Normal tool call rate and mix | Unusual tool invoked, or >5x normal call rate |
| Policy deny rate | Normal deny rate per agent | Spike in denies (possible probing) |
| Credential access | Normal access frequency | Off-hours credential retrieval |
| Data export volume | Normal export frequency | Bulk export request |
| LLM token burn | Normal token consumption | >10x normal token usage in 1 hour |
| Copilot action rate | Normal Copilot write actions/day | Unusually high automated config changes |

### 10.2 Anomaly Pipeline

```
Kinesis Firehose → Lambda (anomaly scorer):
    → Fetch user/agent baseline from Redis
    → Score event against baseline
    → If deviation > threshold:
        → Write anomaly record to DynamoDB
        → EventBridge: AuditAnomalyDetected
            → Notification Service → Security Admin (immediate)
            → Admin Portal WebSocket → Anomaly panel update
```

### 10.3 Anomaly Record

```
AuditAnomaly {
  id: UUID
  detected_at: Timestamp
  actor_type: Enum(user, agent)
  actor_id: UUID
  anomaly_type: Enum(unusual_hours, volume_spike, policy_deny_spike,
                     unusual_tool, credential_access, data_export, token_burn)
  severity: Enum(low, medium, high, critical)
  description: String
  evidence_event_ids: UUID[]      // The events that triggered detection
  baseline: JSONB                 // What was normal
  observed: JSONB                 // What was detected
  status: Enum(new, investigating, acknowledged, dismissed, escalated)
  triaged_by: UUID?
  triaged_at: Timestamp?
  notes: Text?
}
```

## 11. Tamper-Proof Guarantees

| Mechanism | Implementation | Purpose |
|-----------|---------------|---------|
| **S3 Object Lock (WORM)** | Governance mode, 7-year retention | Regulatory: records cannot be deleted or overwritten |
| **Integrity hash chain** | Each record includes SHA-256 hash of (content + previous hash) | Detect tampering: break in chain = tamper evidence |
| **Separate audit account** | Firehose writes cross-account to a dedicated Audit AWS Account | Platform admins cannot access/modify audit data |
| **Write-only IAM** | Firehose role: `s3:PutObject` only, no `DeleteObject` or `PutObjectAcl` | Prevent deletion even with compromised credentials |
| **CloudTrail on audit bucket** | All access to audit S3 logged in audit account's CloudTrail | Audit the audit — detect unauthorized access attempts |
| **Retention lock** | S3 Lifecycle + Object Lock prevents early deletion | Compliance: minimum retention period enforced |

### Cross-Account Architecture

```
Platform Account (writes)                 Audit Account (stores)
┌─────────────────────┐                  ┌─────────────────────────┐
│ Kinesis Firehose     │ ──cross-acct──> │ S3 Audit Data Lake      │
│ (transform + write)  │    write only   │ (Object Lock WORM)      │
│                      │                  │                         │
│ OpenSearch           │ <──read only──  │ Glue Catalog            │
│ (hot query, 90 days) │                  │ Athena (historical)     │
│                      │                  │                         │
│ Audit Platform API   │ ──query──────>  │ Read-only cross-acct    │
│ (in Admin Portal)    │                  │ role for queries        │
└─────────────────────┘                  └─────────────────────────┘

Security admin reads from Platform Account (OpenSearch for hot, Athena for cold).
Nobody in the Platform Account can delete or modify data in the Audit Account.
```

## 12. Retention Policy

| Age | Storage | Format | Access | Cost |
|-----|---------|--------|--------|------|
| 0-90 days | OpenSearch Serverless (hot) | JSON indexed | Full-text search, dashboards, API | $$ |
| 0-1 year | S3 Standard (data lake) | Parquet, partitioned | Athena SQL queries | $ |
| 1-3 years | S3 Infrequent Access | Parquet | Athena (slower), restore on demand | ¢ |
| 3-7 years | S3 Glacier Deep Archive | Parquet | Restore in 12-48h | ¢¢ |
| >7 years | Deleted (unless regulatory hold) | — | — | — |

All transitions automated via S3 Lifecycle policies. Object Lock prevents deletion before 7 years.

## 13. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `AuditAnomalyDetected` | Behavioral deviation detected | Notification, Admin Portal (real-time) |
| `ComplianceGapDetected` | Compliance control coverage drops below threshold | Notification, Admin & Governance |
| `AuditExportCompleted` | Export job finished | Notification (admin) |
| `AuditIntegrityViolation` | Hash chain break detected | Notification (critical), Admin & Governance |

## 14. Deployment

| Component | Runtime | Sizing |
|-----------|---------|--------|
| Audit API Service | ECS Fargate | 1 vCPU / 2GB, 2-4 tasks |
| Firehose Transform Lambdas | Lambda | 256MB, up to 1000 concurrent |
| Anomaly Detection Lambda | Lambda | 512MB, triggered per batch |
| OpenSearch | Serverless | Auto-scales OCUs |
| S3 Data Lake | S3 | Pay per storage |
| Athena | Serverless | Pay per query scanned |
| Glue Crawler | Scheduled | Daily partition discovery |

## 15. Estimated Event Volume

| Source | Events/Day (100 users) | Events/Day (1000 users) |
|--------|----------------------|------------------------|
| API Access | ~50,000 | ~500,000 |
| Config Changes | ~2,000 | ~20,000 |
| Auth Events | ~500 | ~5,000 |
| Agent Tool Invocations | ~100,000 | ~1,000,000 |
| LLM Calls | ~50,000 | ~500,000 |
| Policy Decisions | ~100,000 | ~1,000,000 |
| Copilot Actions | ~5,000 | ~50,000 |
| **Total** | **~307,500** | **~3,075,000** |

At 1KB average per event: ~300MB/day (100 users), ~3GB/day (1000 users).

## 16. Audit Level Controls

### 16.1 Design Principle

Not every organization or department needs full audit coverage at all times. Admins can configure **audit levels** at three scopes — global, department, and individual user — to balance compliance requirements against cost and performance.

However, a **compliance floor** is always enforced: certain event categories cannot be turned off regardless of admin settings, because they are required for security and regulatory compliance.

### 16.2 Audit Levels

| Level | Events Captured | Volume Estimate (per user/day) | Use Case |
|-------|----------------|-------------------------------|----------|
| **Off** | Compliance floor only (see 16.3) | ~50 events | Cost-conscious teams with minimal compliance needs |
| **Essential** | Floor + config changes + auth events + policy denials | ~200 events | Standard departments, cost-effective compliance |
| **Standard** | Essential + API access + tool invocations + LLM call metadata | ~2,500 events | Teams running production AI systems |
| **Full** | Standard + LLM prompt/response content + Copilot conversations + page navigation + anomaly detection | ~3,500 events | High-security teams, regulated industries, incident investigation |

### 16.3 Compliance Floor (always ON, cannot be disabled)

These events are **always captured** regardless of audit level setting, because they are legally or operationally mandatory:

| Event | Reason |
|-------|--------|
| Authentication events (login, logout, failed attempts) | SOC2 CC6.1, ISO 27001 A.9 — access must always be logged |
| Credential lifecycle (create, rotate, delete) | Regulatory — key management must be auditable |
| Role and permission changes | SOC2 CC6.2 — privilege changes are always tracked |
| Policy DENY decisions | Security — denied access attempts are always forensic evidence |
| Guardrail violations | Safety — content/behavioral violations are always logged |
| Deployment events (deploy, rollback, stop) | Change management — production changes always audited |
| Audit config changes | Meta-audit — changes to audit settings themselves are always logged |

### 16.4 Scope Hierarchy and Inheritance

```
Global Default (set by Super Admin)
    │
    ├── Overridden by Department Level (set by Super Admin or Dept Admin)
    │       │
    │       └── Overridden by User Level (set by Super Admin or Dept Admin)
    │
    └── Resolution: most specific scope wins

Example:
    Global: Standard
    Department "Finance": Full        (overrides global for Finance dept)
    User "jane@finance": Essential    (overrides dept for Jane only)
    User "bob@engineering": (none)    (inherits Global → Standard)
```

Rules:
- A lower scope can **reduce** the audit level (e.g., dept=Full but user=Essential) — this is intentional for cost management of low-risk users.
- A lower scope can **increase** the audit level (e.g., global=Essential but user=Full) — this enables focused investigation on specific users.
- Compliance floor **always applies** regardless of level — even "Off" captures mandatory events.
- Only Super Admins can set the global default.
- Dept Admins can set department and user overrides within their department.
- **All audit config changes are themselves audited** (compliance floor rule).

### 16.5 Configuration Data Model

```
AuditConfig {
  id: UUID (PK)
  scope_type: Enum(global, department, user)
  scope_id: String              // "global" | department_name | user_id
  audit_level: Enum(off, essential, standard, full)
  set_by: UUID (FK → User)     // Admin who set this
  effective_from: Timestamp
  notes: String?                // Reason for change
  created_at, updated_at: Timestamp
}
```

Resolved config is cached in Redis for fast lookup in the ingestion pipeline:

```
Redis key: "audit-level:{userId}" → "standard"
TTL: 300s (5 min), invalidated on config change
```

### 16.6 Ingestion Pipeline Filter

The Firehose transformation Lambda checks audit level before processing:

```python
def transform_record(event):
    actor_id = event["actor"]["id"]
    actor_type = event["actor"]["type"]
    event_category = event["action"]["category"]

    # Compliance floor — always pass through
    if is_compliance_floor_event(event):
        return normalize_and_enrich(event)

    # Resolve audit level for this actor
    if actor_type == "agent":
        # Agent inherits its owner's audit level
        owner_id = resolve_agent_owner(actor_id)
        level = get_audit_level(owner_id)  # Redis lookup
    else:
        level = get_audit_level(actor_id)

    # Filter based on level
    if level == "off":
        return None  # Drop (compliance floor already handled above)
    elif level == "essential":
        if event_category in ["config_change", "auth_event", "policy_decision"]:
            return normalize_and_enrich(event)
        return None
    elif level == "standard":
        if event_category in ["config_change", "auth_event", "policy_decision",
                               "api_call", "tool_invocation", "llm_call"]:
            return normalize_and_enrich(event)
        return None
    elif level == "full":
        return normalize_and_enrich(event)  # Everything
```

### 16.7 Admin UI for Audit Controls

```
┌─────────────────────────────────────────────────────────────────┐
│  AUDIT SETTINGS                                                  │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  Global Default                                                  │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │  Audit Level:  [Off] [Essential] [■ Standard] [Full]       │  │
│  │  Set by: admin@corp.com on 2026-03-15                      │  │
│  │  Note: "Standard for all unless overridden"                │  │
│  │  ⚠ Compliance floor always active regardless of setting    │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                  │
│  Department Overrides                                            │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │  Department       │ Level     │ Set By        │ Est. Cost  │  │
│  │  ─────────────────┼───────────┼───────────────┼──────────  │  │
│  │  Finance          │ Full      │ admin@corp    │ +$180/mo   │  │
│  │  Engineering      │ Standard  │ (inherited)   │ baseline   │  │
│  │  Marketing        │ Essential │ admin@corp    │ -$120/mo   │  │
│  │  [+ Add Override]                                          │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                  │
│  User Overrides                                                  │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │  User             │ Dept      │ Level    │ Reason          │  │
│  │  ─────────────────┼───────────┼──────────┼───────────────  │  │
│  │  jane@finance     │ Finance   │ Essential│ Low-risk role   │  │
│  │  bob@eng (invest.)│ Eng       │ Full     │ Incident #4521  │  │
│  │  [+ Add Override]                                          │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                  │
│  Estimated Monthly Impact                                        │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │  Current config: ~185K events/day │ ~$840/month            │  │
│  │  If all Full:    ~350K events/day │ ~$1,560/month          │  │
│  │  If all Off:     ~15K events/day  │ ~$320/month            │  │
│  └────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

### 16.8 Audit Level Change Events

Every change to audit configuration is itself audited (compliance floor):

```json
{
  "action.category": "config_change",
  "action.operation": "audit_config.update",
  "detail": {
    "scope_type": "department",
    "scope_id": "Finance",
    "before": { "audit_level": "standard" },
    "after": { "audit_level": "full" },
    "reason": "Regulatory audit preparation"
  },
  "compliance.controls": ["SOC2-CC6.1", "META-AUDIT"],
  "compliance.risk_level": "high"
}
```

## 17. Performance Impact Analysis

### 17.1 Hot Path Latency Impact

The audit system is designed to be **non-blocking** — no user-facing API call waits for audit to complete.

| Component | Added Latency | Mechanism | User-Visible? |
|-----------|-------------|-----------|---------------|
| API Gateway access log | 0ms | Built-in async logging to CloudWatch/Firehose | No |
| EventBridge publish | 1-3ms | Async fire-and-forget from services | No — publishes after response sent |
| Cognito auth event | 0ms | Built-in CloudWatch/Firehose integration | No |
| Bedrock model invocation log | 0ms | Built-in Bedrock logging to S3/CloudWatch | No |
| AgentCore CloudTrail | 0ms | Built-in AWS service | No |
| Application telemetry (Copilot, navigation) | 1-2ms | Async HTTP POST to Firehose from frontend/BFF | No — fire-and-forget |

**Total added latency to user-facing requests: 0-3ms** (async, non-blocking).

The only scenario where audit impacts performance is **ingestion pipeline backpressure** — if Firehose or Lambda can't keep up with event volume. Mitigations:

| Risk | Mitigation |
|------|-----------|
| Firehose throughput limit | Auto-scales; default 1MB/s per shard, up to 5MB/s. At 3GB/day (1000 users) = 35KB/s — well within limits |
| Lambda cold starts | Provisioned concurrency for transform Lambda (10 instances) |
| OpenSearch ingestion lag | Firehose buffers up to 5 minutes; acceptable for audit (not real-time alerting) |
| Redis cache miss (audit level lookup) | Fallback to DynamoDB with <10ms read; cache refill is async |

### 17.2 Platform Service Impact

Each service publishes events to EventBridge. The overhead per service:

| Service | Events/Request | Overhead |
|---------|---------------|----------|
| Agent Management | 1 event per create/update/delete | <1ms (async EventBridge PutEvent) |
| Skill Registry | 1-2 events per approval workflow step | <1ms |
| MOB Orchestration | 1 event per config change | <1ms |
| System Generator | 2-5 events per generation session | <2ms total |
| Deployment Service | 5-8 events per deploy pipeline | Already async (Step Functions) |
| Guardrail Service | 0 extra (violation events already published) | 0ms |

**Bottom line: platform services see <3ms additional overhead from audit, all asynchronous.**

### 17.3 Storage Growth Rate

| Scale | Daily Ingest | Monthly Storage (S3) | Monthly OpenSearch (90-day) |
|-------|-------------|---------------------|---------------------------|
| 100 users, Standard | ~250MB | ~7.5GB | ~22GB |
| 100 users, Full | ~350MB | ~10.5GB | ~31GB |
| 500 users, Standard | ~1.25GB | ~37GB | ~112GB |
| 500 users, Full | ~1.75GB | ~52GB | ~157GB |
| 1000 users, Standard | ~2.5GB | ~75GB | ~225GB |
| 1000 users, Full | ~3.5GB | ~105GB | ~315GB |

OpenSearch Serverless auto-scales OCUs based on index size and query load. S3 Parquet compression typically achieves 5-10x over raw JSON.

## 18. Cost Analysis

### 18.1 Cost Breakdown by Component

| Component | Pricing Model | Unit Cost |
|-----------|-------------|-----------|
| **Kinesis Data Firehose** | Per GB ingested | $0.029/GB |
| **Lambda (transform)** | Per invocation + duration | $0.20/1M invocations + $0.0000167/GB-s |
| **S3 Standard** | Per GB stored + requests | $0.023/GB/mo + $0.005/1K PUT |
| **S3 Infrequent Access** | Per GB stored | $0.0125/GB/mo |
| **S3 Glacier Deep Archive** | Per GB stored | $0.00099/GB/mo |
| **OpenSearch Serverless** | Per OCU-hour (indexing + search) | $0.24/OCU-hour |
| **Athena** | Per TB scanned | $5.00/TB |
| **Glue Crawler** | Per DPU-hour | $0.44/DPU-hour |
| **Lambda (anomaly detection)** | Per invocation | $0.20/1M invocations |

### 18.2 Monthly Cost Estimates by Scale and Level

#### 100 Users

| Component | Off | Essential | Standard | Full |
|-----------|-----|-----------|----------|------|
| Events/day | ~5K | ~20K | ~250K | ~350K |
| Firehose | $0.50 | $2 | $8 | $11 |
| Lambda (transform) | $1 | $3 | $15 | $20 |
| S3 (current year) | $1 | $3 | $8 | $11 |
| OpenSearch (min 4 OCU) | — | — | $700 | $700 |
| Athena (10 queries/mo) | $1 | $1 | $2 | $3 |
| Anomaly detection | — | — | — | $5 |
| **Monthly Total** | **~$4** | **~$9** | **~$733** | **~$750** |
| **Without OpenSearch** | **~$4** | **~$9** | **~$33** | **~$50** |

#### 500 Users

| Component | Off | Essential | Standard | Full |
|-----------|-----|-----------|----------|------|
| Events/day | ~25K | ~100K | ~1.25M | ~1.75M |
| Firehose | $2 | $10 | $40 | $55 |
| Lambda (transform) | $5 | $12 | $65 | $90 |
| S3 (current year) | $3 | $10 | $40 | $55 |
| OpenSearch (~6 OCU) | — | — | $1,050 | $1,050 |
| Athena (30 queries/mo) | $2 | $5 | $10 | $15 |
| Anomaly detection | — | — | — | $25 |
| **Monthly Total** | **~$12** | **~$37** | **~$1,205** | **~$1,290** |
| **Without OpenSearch** | **~$12** | **~$37** | **~$155** | **~$240** |

#### 1000 Users

| Component | Off | Essential | Standard | Full |
|-----------|-----|-----------|----------|------|
| Events/day | ~50K | ~200K | ~2.5M | ~3.5M |
| Firehose | $5 | $20 | $80 | $110 |
| Lambda (transform) | $10 | $25 | $130 | $180 |
| S3 (current year) | $5 | $18 | $75 | $105 |
| OpenSearch (~8 OCU) | — | — | $1,400 | $1,400 |
| Athena (50 queries/mo) | $3 | $8 | $18 | $25 |
| Anomaly detection | — | — | — | $50 |
| **Monthly Total** | **~$23** | **~$71** | **~$1,703** | **~$1,870** |
| **Without OpenSearch** | **~$23** | **~$71** | **~$303** | **~$470** |

### 18.3 Cost Summary Chart

```
Monthly cost by scale and level:

        Off     Essential   Standard    Full
100u    $4      $9          $733        $750       ← OpenSearch floor dominates
500u    $12     $37         $1,205      $1,290
1000u   $23     $71         $1,703      $1,870

Without OpenSearch (S3 + Athena only):
100u    $4      $9          $33         $50
500u    $12     $37         $155        $240
1000u   $23     $71         $303        $470
```

### 18.4 Key Cost Insight: OpenSearch is the Decision Point

OpenSearch Serverless has a **minimum 4 OCU floor** (~$700/month) regardless of data volume. This is the dominant cost at small scale.

**Recommendation**: make OpenSearch optional per the admin toggle:

| Admin Setting | Query Capability | Monthly Cost (100 users, Standard) |
|---------------|-----------------|-----------------------------------|
| **S3 + Athena only** (batch mode) | SQL queries, 5-30 second response time | ~$33 |
| **S3 + Athena + OpenSearch** (real-time mode) | Full-text search, dashboards, <1 second | ~$733 |

Admins choose: **"Do we need real-time audit search and dashboards, or is batch SQL sufficient?"**

This should be exposed as a separate toggle in the Audit Settings UI:

```
Query Engine:
  [■ Batch Mode (S3 + Athena)] — $33/mo estimated
  [  Real-time Mode (+ OpenSearch)] — $733/mo estimated
      ⚠ Enables: real-time search, dashboards, live anomaly panel
      ⚠ Minimum fixed cost: ~$700/mo regardless of event volume
```

### 18.5 Cost Optimization Strategies

| Strategy | Savings | Tradeoff |
|----------|---------|----------|
| Use "Essential" for low-risk departments | ~70% event volume reduction | Less visibility into normal API usage |
| Batch mode (no OpenSearch) | ~$700/mo saved | No real-time search; queries take 5-30 seconds |
| Shorter OpenSearch retention (30 days vs 90) | ~30% OpenSearch storage | Less hot data for investigation |
| Parquet compression in S3 | 5-10x storage reduction | Already included in estimates |
| S3 Intelligent-Tiering instead of manual lifecycle | Auto-optimizes storage class | Small per-object monitoring fee |
| Reserved OCU pricing for OpenSearch | Up to 30% discount | Requires commitment |

## 19. Performance vs. Cost Tradeoff Summary

```
                        ┌─────────────────────────────────────────────┐
                        │              FULL + Real-time               │
                        │   Complete visibility, instant search,      │
                        │   anomaly detection, compliance dashboards  │
                 Cost   │   ~$750-1,870/mo depending on scale         │
                  ▲     ├─────────────────────────────────────────────┤
                  │     │              STANDARD + Real-time           │
                  │     │   All operations except content/navigation  │
                  │     │   Real-time search and dashboards           │
                  │     │   ~$733-1,703/mo                            │
                  │     ├─────────────────────────────────────────────┤
                  │     │         STANDARD + Batch                    │
                  │     │   Same coverage, Athena SQL queries only    │
                  │     │   ~$33-303/mo  ← BEST VALUE                │
                  │     ├─────────────────────────────────────────────┤
                  │     │              ESSENTIAL                      │
                  │     │   Config changes + auth + policy denials    │
                  │     │   ~$9-71/mo                                 │
                  │     ├─────────────────────────────────────────────┤
                  │     │              OFF (compliance floor)         │
                  │     │   Minimum mandatory events only             │
                  │     │   ~$4-23/mo                                 │
                  └─────┴─────────────────────────────────────────────┘
                                    Visibility ──────────────────────►

Recommended starting point: Standard + Batch ($33-303/mo)
    → Upgrade to Real-time when investigation/compliance needs justify $700/mo floor
    → Set Finance/Legal to Full, Engineering to Standard, Marketing to Essential
    → Override individual users to Full during active investigations

Performance impact: 0-3ms async (non-blocking) at all levels
```
