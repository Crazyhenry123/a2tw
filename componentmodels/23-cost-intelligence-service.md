# Component Model: Cost Intelligence & Metering Service

## 1. Overview

Enterprise cost tracing and metering platform that tracks every token consumed, every API called, and every infrastructure resource used — attributed to the specific user, agent, MOB, workspace, and deployed system that incurred the cost. Provides full drill-down from organization → department → individual, and from monthly summary → daily breakdown → single invocation. Users see their own consumption; admins see everything from every angle.

This is the **financial observability layer** of the platform — not just "how much did we spend?" but "who spent it, on what, why, and is it trending up or down?"

## 2. Mapped User Stories

- **EP-09**: US-0901 (cost overview in user dashboard), US-0904 (AWS resource status)
- **EP-11**: US-1102 (quota management — cost as a quota dimension)
- **EP-13**: US-1301 (global resource usage overview), US-1302 (department usage), US-1303 (employee usage), US-1304 (usage report export)

## 3. Responsibilities

1. **Token Metering**: capture every Bedrock model invocation with input/output token counts, attributed to the originating user, agent, and system.
2. **Infrastructure Cost Attribution**: allocate compute, storage, and service costs to the entities that generated them.
3. **Cost Computation**: apply pricing models (Bedrock per-token pricing, AgentCore, S3, etc.) to raw usage to produce dollar amounts.
4. **Multi-Dimensional Aggregation**: pre-compute rollups by user, department, org, agent, MOB, workspace, system, model, time period.
5. **User Self-Service Dashboard**: let each user see their own consumption with full breakdown.
6. **Admin Analytics**: multi-angle drill-down, comparison, trend analysis, anomaly flagging.
7. **Budget & Threshold Management**: set budgets at org/dept/user level, alert on approach and breach.
8. **Report Generation**: produce scheduled and on-demand financial reports (PDF/CSV).
9. **Cost Forecasting**: project future costs based on usage trends.

## 4. Cost Categories

### 4.1 AI Costs (Direct — Per-Token)

| Cost Type | Source | Attribution Grain | Pricing Model |
|-----------|--------|-------------------|---------------|
| **Bedrock Model Invocations** | Bedrock model invocation logs | Per invocation → agent → user | Per input/output token by model |
| **Bedrock Knowledge Base Queries** | KB retrieval logs | Per query → MOB → user | Per query |
| **Bedrock Guardrails Evaluation** | Guardrail invocation logs | Per evaluation → agent → user | Per 1K text units |
| **Expert Agent (System Generator)** | System Generator service | Per generation session → user | Per token (high-capability model) |
| **Platform Copilot** | Copilot service | Per session → user | Per token by model tier (Haiku/Sonnet/Opus) |

### 4.2 Platform Costs (Indirect — Allocated)

| Cost Type | Source | Attribution Method | Pricing Model |
|-----------|--------|-------------------|---------------|
| **AgentCore Runtime** | AgentCore usage metrics | Per deployed system → user | Per compute-hour |
| **AgentCore Gateway** | Gateway invocation metrics | Per Workspace → user | Per request |
| **S3 Storage** | S3 usage per bucket/prefix | Per knowledge base / skill artifact → user | Per GB-month |
| **DynamoDB** | DynamoDB per-table metrics | Per Memory usage (workspace/MOB) → user | Per RRU/WRU |
| **OpenSearch** | Query/index metrics | Shared cost, allocated by query volume | Per OCU-hour (allocated) |

### 4.3 External Costs (Pass-Through)

| Cost Type | Source | Attribution |
|-----------|--------|-------------|
| **User's AWS Resources** | CloudWatch billing metrics | Per user's credential account |
| **Third-Party Tool APIs** | Gateway Interceptor metering | Per tool invocation → agent → user |

## 5. Metering Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        METERING SOURCES                              │
│                                                                     │
│  ┌──────────────┐  ┌──────────────────┐  ┌───────────────────────┐  │
│  │ Bedrock      │  │ AgentCore        │  │ Platform Services     │  │
│  │ Model Logs   │  │ CloudWatch       │  │ EventBridge           │  │
│  │              │  │ Metrics          │  │                       │  │
│  │ Per-invocation│  │ Runtime hours    │  │ Copilot sessions      │  │
│  │ token counts  │  │ Gateway requests │  │ Generation sessions   │  │
│  │ model ID      │  │ per-system       │  │ KB queries            │  │
│  │ latency       │  │                  │  │ Guardrail evaluations │  │
│  └──────┬───────┘  └────────┬─────────┘  └───────────┬───────────┘  │
│         │                   │                        │              │
│  ┌──────────────┐  ┌──────────────────┐                            │
│  │ S3 Storage   │  │ AWS Cost &       │                            │
│  │ Inventory    │  │ Usage Report     │                            │
│  │              │  │ (CUR)            │                            │
│  │ Per-prefix   │  │                  │                            │
│  │ size metrics  │  │ Infra-level cost │                            │
│  └──────┬───────┘  └────────┬─────────┘                            │
└─────────┼───────────────────┼────────────┼──────────────────────────┘
          │                   │            │
          ▼                   ▼            ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    METERING PIPELINE                                 │
│                                                                     │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  Kinesis Data Stream: "cost-metering-stream"                 │   │
│  └─────────────────────────┬────────────────────────────────────┘   │
│                            │                                        │
│  ┌─────────────────────────▼────────────────────────────────────┐   │
│  │  Lambda: Metering Processor                                   │   │
│  │                                                               │   │
│  │  1. Parse raw usage event                                     │   │
│  │  2. Resolve attribution chain:                                │   │
│  │     invocation → agent → MOB → workspace → user → department  │   │
│  │  3. Apply pricing:                                            │   │
│  │     token count × model price = dollar amount                 │   │
│  │  4. Write to:                                                 │   │
│  │     a. DynamoDB (real-time aggregation counters)              │   │
│  │     b. S3 (raw metering records for reconciliation)           │   │
│  │  5. Check budget thresholds → alert if approaching/exceeded   │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                     │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  Scheduled Aggregation (EventBridge Scheduler, hourly)        │   │
│  │                                                               │   │
│  │  Roll up DynamoDB counters into pre-computed aggregates:      │   │
│  │  - Per user: hourly, daily, monthly                           │   │
│  │  - Per department: daily, monthly                             │   │
│  │  - Per org: daily, monthly                                    │   │
│  │  - Per agent / MOB / workspace / system: daily, monthly       │   │
│  │  - Per model: daily, monthly                                  │   │
│  │  - Cost forecasts (linear + seasonal projection)              │   │
│  └──────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘
```

## 6. Attribution Chain

Every cost record traces back through the full hierarchy:

```
Single Bedrock Invocation ($0.0034)
    │
    ├── model_id: claude-sonnet-4-6-v1
    ├── input_tokens: 1,200  ($0.0012)
    ├── output_tokens: 800   ($0.0022)
    │
    ├── Invoked by:
    │   └── agent_id: agent-001 ("DataBot")
    │       └── member of:
    │           └── mob_id: mob-001 ("Data Analysis Team")
    │               └── part of:
    │                   └── workspace_id: ws-001 ("Quarterly Reporting")
    │                       └── deployed as:
    │                           └── deployment_id: deploy-001
    │
    └── Owned by:
        └── user_id: user-001 ("Jane Smith")
            └── department: "Data Engineering"
                └── organization: "Acme Corp"
```

This means the same $0.0034 appears in:
- Jane Smith's personal cost breakdown
- DataBot agent's cost
- Data Analysis Team MOB's cost
- Quarterly Reporting workspace's cost
- Data Engineering department's cost
- Organization total

No double-counting — the cost is attributed once but **visible from every angle**.

## 7. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| Metering Stream | Kinesis Data Stream |
| Metering Processor | Lambda (event-driven) |
| Real-time Counters | DynamoDB (atomic increments via `UpdateItem ADD`) |
| Raw Records | S3 (Parquet, partitioned by date/user) |
| Aggregation | Lambda (scheduled hourly via EventBridge Scheduler) |
| Cache | ElastiCache Redis — dashboard data, current-period rollups |
| Report Generation | Lambda + WeasyPrint (PDF) / csv module |
| Pricing Database | DynamoDB — model pricing table (admin-managed) |

## 8. API Surface

### User Self-Service APIs

| Method | Path | Description |
|--------|------|-------------|
| GET | /api/v1/cost/my/summary | Current user's cost summary (current period) |
| GET | /api/v1/cost/my/breakdown | Breakdown by agent, MOB, workspace, model |
| GET | /api/v1/cost/my/trend | Daily/weekly/monthly trend chart data |
| GET | /api/v1/cost/my/agents/:agentId | Cost detail for a specific agent |
| GET | /api/v1/cost/my/workspaces/:wsId | Cost detail for a specific workspace |
| GET | /api/v1/cost/my/invocations | Raw invocation-level cost log (paginated) |
| GET | /api/v1/cost/my/budget | User's budget status and remaining |
| GET | /api/v1/cost/my/forecast | Projected month-end cost |

### Admin Analytics APIs

| Method | Path | Description |
|--------|------|-------------|
| GET | /api/v1/admin/cost/org/summary | Organization-wide cost summary |
| GET | /api/v1/admin/cost/org/breakdown | Org breakdown by department, model, cost category |
| GET | /api/v1/admin/cost/org/trend | Org-level trend chart data |
| GET | /api/v1/admin/cost/departments | All departments with cost summary |
| GET | /api/v1/admin/cost/departments/:deptId | Department detail with user breakdown |
| GET | /api/v1/admin/cost/departments/:deptId/trend | Department trend |
| GET | /api/v1/admin/cost/users/:userId | Individual user cost detail |
| GET | /api/v1/admin/cost/users/:userId/breakdown | User breakdown by agent/model/workspace |
| GET | /api/v1/admin/cost/models | Cost breakdown by Bedrock model |
| GET | /api/v1/admin/cost/systems | Cost by deployed AI system |
| GET | /api/v1/admin/cost/top-consumers | Top N users/agents/systems by cost |
| GET | /api/v1/admin/cost/anomalies | Cost anomalies (unusual spikes) |
| GET | /api/v1/admin/cost/forecast | Org/dept/user projected costs |
| POST | /api/v1/admin/cost/reports | Generate cost report (PDF/CSV) |
| GET | /api/v1/admin/cost/reports/:id | Download generated report |

### Budget Management APIs

| Method | Path | Description |
|--------|------|-------------|
| GET | /api/v1/admin/cost/budgets | List all budgets |
| POST | /api/v1/admin/cost/budgets | Create budget (org/dept/user scope) |
| PUT | /api/v1/admin/cost/budgets/:id | Update budget |
| DELETE | /api/v1/admin/cost/budgets/:id | Remove budget |
| GET | /api/v1/admin/cost/budgets/status | Budget utilization dashboard |

### Pricing Management APIs

| Method | Path | Description |
|--------|------|-------------|
| GET | /api/v1/admin/cost/pricing | Current pricing table |
| PUT | /api/v1/admin/cost/pricing | Update pricing (when AWS updates rates) |

## 9. Data Model

### 9.1 Raw Metering Record (S3, immutable)

```json
{
  "metering_id": "mtr-uuid",
  "timestamp": "2026-04-11T10:30:00.123Z",
  "cost_category": "ai_model_invocation",

  "usage": {
    "model_id": "anthropic.claude-sonnet-4-6-v1",
    "input_tokens": 1200,
    "output_tokens": 800,
    "total_tokens": 2000,
    "invocation_count": 1,
    "latency_ms": 1450
  },

  "cost": {
    "input_cost_usd": 0.0036,
    "output_cost_usd": 0.0120,
    "total_cost_usd": 0.0156,
    "pricing_version": "2026-04-01"
  },

  "attribution": {
    "user_id": "user-001",
    "user_name": "Jane Smith",
    "department": "Data Engineering",
    "agent_id": "agent-001",
    "agent_name": "DataBot",
    "mob_id": "mob-001",
    "workspace_id": "ws-001",
    "deployment_id": "deploy-001",
    "triggered_by": "agent_runtime"
  },

  "context": {
    "trace_id": "1-abc-def",
    "request_id": "req-uuid",
    "source": "bedrock_model_log"
  }
}
```

### 9.2 DynamoDB Aggregation Tables

#### Real-Time Counters (atomic increments)

```
CostCounter {
  pk: "{scope}#{scope_id}#{period}"    // "user#user-001#2026-04"
  sk: "{dimension}"                     // "total" | "model#claude-sonnet" | "agent#agent-001"
  tokens_in: BigInt         // Atomic ADD
  tokens_out: BigInt
  invocations: BigInt
  cost_usd: Decimal         // Atomic ADD (stored as integer cents for precision)
  last_updated: Timestamp
}

// Example keys:
// pk="user#user-001#2026-04", sk="total"                    → Jane's April total
// pk="user#user-001#2026-04", sk="model#claude-sonnet"      → Jane's Sonnet spend in April
// pk="user#user-001#2026-04", sk="agent#agent-001"          → Jane's DataBot spend in April
// pk="user#user-001#2026-04-11", sk="total"                 → Jane's daily total
// pk="dept#data-engineering#2026-04", sk="total"             → Dept April total
// pk="org#acme#2026-04", sk="total"                          → Org April total
// pk="org#acme#2026-04", sk="dept#data-engineering"          → Org→Dept breakdown
// pk="model#claude-sonnet#2026-04", sk="total"               → Model April total
// pk="system#deploy-001#2026-04", sk="total"                 → System April total
```

#### Pre-Computed Aggregates (written by hourly scheduler)

```
CostAggregate {
  pk: "{scope}#{scope_id}"              // "user#user-001"
  sk: "{period_type}#{period_value}"    // "daily#2026-04-11" | "monthly#2026-04"
  breakdown: JSONB {
    "total": { tokens_in, tokens_out, cost_usd, invocations },
    "by_model": { "claude-sonnet": {...}, "claude-haiku": {...} },
    "by_agent": { "agent-001": {...}, "agent-002": {...} },
    "by_workspace": { "ws-001": {...} },
    "by_category": { "ai_model": {...}, "platform": {...} },
    "by_cost_type": { "bedrock": {...}, "agentcore": {...}, "storage": {...} }
  },
  forecast: JSONB? {
    "projected_month_end_usd": 245.50,
    "trend": "increasing",
    "percent_change_vs_last_month": 12.3
  }
}
```

### 9.3 Budget

```
Budget {
  id: UUID (PK)
  scope_type: Enum(organization, department, user)
  scope_id: String
  period_type: Enum(monthly, quarterly, annual)
  budget_amount_usd: Decimal
  alert_thresholds: Int[]       // [50, 80, 90, 100, 120] (percentages)
  current_spend_usd: Decimal    // Updated by metering pipeline
  current_period: String        // "2026-04"
  status: Enum(active, paused)
  created_by: UUID
  created_at, updated_at: Timestamp
}
```

### 9.4 Pricing Table

```
PricingEntry {
  model_id: String (PK)        // "anthropic.claude-sonnet-4-6-v1"
  effective_from: Date (SK)
  input_price_per_1k_tokens: Decimal
  output_price_per_1k_tokens: Decimal
  notes: String?                // "Price reduction effective 2026-04-01"
}
```

## 10. User Cost Dashboard (User Portal)

```
┌─────────────────────────────────────────────────────────────────┐
│  MY COST DASHBOARD                           April 2026         │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌── Summary ────────────────────────────────────────────────┐  │
│  │  This Month      │ Budget Used    │ Forecast    │ Trend   │  │
│  │  $127.45         │ ████████░░ 63% │ $198 EOM    │ ↗ +12%  │  │
│  │  1.8M tokens     │ of $200 budget │             │         │  │
│  └──────────────────┴────────────────┴─────────────┴─────────┘  │
│                                                                 │
│  ┌── Daily Spend (last 30 days) ─────────────────────────────┐  │
│  │  $8 ┤                                                      │  │
│  │     ┤    ╭╮      ╭─╮                          ╭╮          │  │
│  │  $6 ┤╭╮  ││ ╭╮   │ │    ╭╮                    ││          │  │
│  │     ┤││╭╮│╰╮││╭──╮│ │╭╮  ││╭─╮╭╮ ╭╮╭╮ ╭╮╭╮  ╭╮││          │  │
│  │  $4 ┤│││││ │││╯  ╰╯ ╰╯╰──╯╰╯ ╰╯╰╯╰╯╰╯╰╯╰╯╰──╯╰╯╰╯         │  │
│  │     ┤│╰╯╰╯ ╰╯                                              │  │
│  │  $2 ┤╯                                                      │  │
│  │     ┴──────────────────────────────────────────────────────│  │
│  │     Mar 12                                      Apr 11     │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                 │
│  ┌── Breakdown ──────────────────────────────────────────────┐  │
│  │                                                            │  │
│  │  By Agent              │  By Model              │ By Use   │  │
│  │  ──────────────────    │  ──────────────────     │ ──────── │  │
│  │  DataBot     $52.30    │  Claude Sonnet $89.20   │ Runtime  │  │
│  │  CodeAssist  $38.10    │  Claude Haiku  $21.40   │  $98.40  │  │
│  │  QABot       $22.50    │  Claude Opus   $16.85   │ Copilot  │  │
│  │  Copilot     $14.55    │                         │  $14.55  │  │
│  │                        │                         │ GenStudio│  │
│  │                        │                         │  $14.50  │  │
│  └────────────────────────┴─────────────────────────┴──────────┘  │
│                                                                 │
│  ┌── Top Invocations (click to expand) ──────────────────────┐  │
│  │  Apr 11 09:36  DataBot → sql_query        450 tok  $0.007  │  │
│  │  Apr 11 09:37  DataBot → chart_generator  1200 tok $0.019  │  │
│  │  Apr 11 09:40  CodeAssist → code_interp.  3200 tok $0.051  │  │
│  │  [View all invocations...]                                 │  │
│  └────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

## 11. Admin Cost Analytics (Admin Portal)

### 11.1 Organization Overview

```
┌─────────────────────────────────────────────────────────────────┐
│  COST INTELLIGENCE — Organization                April 2026     │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌── Totals ─────────────────────────────────────────────────┐  │
│  │  Month-to-Date  │ Projected EOM  │ vs Last Month │ Budget │  │
│  │  $12,340        │ $19,200        │ ↗ +18%        │ 62% of │  │
│  │  156M tokens    │                │               │ $31K   │  │
│  └─────────────────┴────────────────┴───────────────┴────────┘  │
│                                                                 │
│  ┌── By Department ──────────────────────────────────────────┐  │
│  │  Data Engineering   ████████████████████████  $5,230  42%  │  │
│  │  Finance            ██████████████           $3,100  25%  │  │
│  │  Engineering        ████████████             $2,410  20%  │  │
│  │  Marketing          ████                     $980    8%   │  │
│  │  Legal              ██                       $620    5%   │  │
│  │  [Click any department to drill down]                      │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                 │
│  ┌── By Model ───────────┐  ┌── By Cost Category ────────────┐  │
│  │  Claude Sonnet  $7,200 │  │  Bedrock Models     $9,800    │  │
│  │  Claude Opus    $3,100 │  │  AgentCore Runtime  $1,400    │  │
│  │  Claude Haiku   $1,600 │  │  Storage (S3/DB)    $640      │  │
│  │  Titan Embed    $440   │  │  Knowledge Base     $320      │  │
│  │                        │  │  Other              $180      │  │
│  └────────────────────────┘  └────────────────────────────────┘  │
│                                                                 │
│  ┌── Top Consumers ──────────────────────────────────────────┐  │
│  │  Rank │ Entity          │ Type  │ MTD Cost │ Trend         │  │
│  │  1    │ DataBot         │ Agent │ $2,340   │ ↗ +25%        │  │
│  │  2    │ ReportGenerator │ System│ $1,890   │ → stable      │  │
│  │  3    │ Jane Smith      │ User  │ $1,560   │ ↗ +15%        │  │
│  │  4    │ FinanceBot      │ Agent │ $1,230   │ ↘ -8%         │  │
│  │  5    │ CodeAssist      │ Agent │ $980     │ → stable      │  │
│  │  [View all...]                                             │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                 │
│  ┌── Cost Anomalies ─────────────────────────────────────────┐  │
│  │  ⚠ User bob@eng: 340% cost increase vs 7-day average      │  │
│  │  ⚠ System deploy-003: token burn 5x normal rate            │  │
│  │  [View all anomalies...]                                   │  │
│  └────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

### 11.2 Admin Drill-Down Dimensions

Admins can pivot and drill across these dimensions:

```
Organization ($12,340)
  ├── By Department
  │   └── Data Engineering ($5,230)
  │       ├── By User
  │       │   └── Jane Smith ($1,560)
  │       │       ├── By Agent
  │       │       │   ├── DataBot ($840)
  │       │       │   │   ├── By Model
  │       │       │   │   │   ├── Claude Sonnet ($620)
  │       │       │   │   │   └── Claude Haiku ($220)
  │       │       │   │   ├── By Tool
  │       │       │   │   │   ├── sql_query ($310)
  │       │       │   │   │   ├── chart_generator ($280)
  │       │       │   │   │   └── data_profiler ($250)
  │       │       │   │   └── By Day
  │       │       │   │       ├── Apr 11: $45
  │       │       │   │       ├── Apr 10: $38
  │       │       │   │       └── ...
  │       │       │   └── CodeAssist ($420)
  │       │       ├── By Workspace
  │       │       │   └── Quarterly Reporting ($1,200)
  │       │       │       └── By Deployed System
  │       │       │           └── deploy-001 ($1,100)
  │       │       └── By Cost Category
  │       │           ├── Bedrock Models ($1,280)
  │       │           ├── AgentCore ($180)
  │       │           └── Storage ($100)
  │       └── Bob Chen ($980)
  ├── By Model (across entire org)
  ├── By Cost Category (across entire org)
  ├── By Deployed System (across entire org)
  └── By Time Period (trend view)
```

## 12. Budget Management

### 12.1 Budget Hierarchy

```
Organization Budget: $31,000/month
    ├── Data Engineering: $8,000/month
    │   ├── Jane Smith: $2,000/month (override)
    │   └── Others: inherit department pro-rata
    ├── Finance: $6,000/month
    ├── Engineering: $5,000/month
    └── Unallocated: $12,000 (buffer)
```

### 12.2 Alert Thresholds

Each budget has configurable alert thresholds:

| Threshold | Action |
|-----------|--------|
| 50% consumed | Info notification to user |
| 80% consumed | Warning notification to user + department admin |
| 90% consumed | Urgent notification to user + department admin + org admin |
| 100% consumed | Alert all + optionally soft-throttle (reduce to cheaper model) |
| 120% consumed | Alert all + optionally hard-block (requires admin override to continue) |

### 12.3 Enforcement Options (admin-configurable)

| On budget exceeded | Behavior |
|-------------------|----------|
| **Notify only** (default) | Alerts sent, no enforcement |
| **Soft throttle** | New invocations route to cheapest model (Haiku); existing deployed systems unaffected |
| **Hard block** | New agent/system creation blocked; existing systems continue; admin can override |
| **Full stop** | All non-critical systems paused; admin must resume (extreme, for runaway costs) |

## 13. Cost Forecasting

```
Forecast Method:
    1. Compute daily run-rate from last 7 days (weighted recent)
    2. Apply day-of-week seasonality adjustment
    3. Project to month-end
    4. Include scheduled deployments/decommissions if known

Output:
    {
      "projected_month_end_usd": 19200,
      "confidence_interval": [17800, 20600],  // 80% CI
      "trend": "increasing",
      "percent_change_vs_last_month": 18.3,
      "top_driver": "New deployment deploy-003 went live Apr 8",
      "recommendation": "Consider routing low-priority agents to Claude Haiku to save ~$2,400/month"
    }
```

## 14. Cost Report Templates

| Report | Audience | Frequency | Format |
|--------|----------|-----------|--------|
| Organization Monthly Summary | CFO, VP Engineering | Monthly | PDF |
| Department Cost Allocation | Department Heads | Monthly | PDF + CSV |
| User Consumption Detail | Team Leads | Weekly/Monthly | CSV |
| Model Usage & Efficiency | Platform Team | Monthly | PDF |
| Budget Variance Report | Finance | Monthly | PDF + CSV |
| Cost Anomaly Summary | Security/Finance | Weekly | PDF |
| Chargeback Report | Finance (inter-dept billing) | Monthly | CSV |

## 15. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `BudgetThresholdReached` | Spend hits alert threshold | Notification, Admin Portal |
| `BudgetExceeded` | Spend exceeds 100% | Notification, Identity Service (throttle quotas) |
| `CostAnomalyDetected` | Unusual cost spike | Notification, Admin Portal |
| `CostReportGenerated` | Scheduled report completed | Notification (delivery) |

## 16. Integration with Existing Services

| Service | Integration |
|---------|------------|
| **Identity & Access** | Resolve user → department mapping; enforce quota throttles on budget breach |
| **Monitoring & Alerting** | Cost metrics appear in user dashboard; cost alerts in alert stream |
| **Admin & Governance** | Cost analytics power EP-13 usage dashboards |
| **Platform Copilot** | Copilot can answer "how much have I spent this month?" and "which agent costs the most?" using read tools |
| **Centralized Audit** | Cost events (budget changes, anomalies) are audited |
| **Notification** | Budget alerts, cost anomaly alerts, report delivery |

## 17. Deployment

| Component | Runtime | Sizing |
|-----------|---------|--------|
| Cost Intelligence API | ECS Fargate | 0.5 vCPU / 1GB, 2-4 tasks |
| Metering Processor Lambda | Lambda | 256MB, up to 500 concurrent |
| Aggregation Lambda | Lambda | 512MB, triggered hourly |
| Report Generation Lambda | Lambda | 1GB, triggered on demand / scheduled |
| Kinesis Data Stream | 2-4 shards (scales with event volume) |
| DynamoDB | On-demand (counter tables + aggregates) |
| S3 | Raw metering records (Parquet, partitioned) |
| Redis | Dashboard cache, current-period rollups |

## 18. Estimated Service Cost

The Cost Intelligence Service itself has a cost:

| Component | 100 users | 500 users | 1000 users |
|-----------|-----------|-----------|------------|
| Kinesis (2 shards) | $30 | $30 | $60 (4 shards) |
| Lambda (metering) | $5 | $20 | $40 |
| Lambda (aggregation) | $2 | $5 | $10 |
| DynamoDB (counters) | $10 | $30 | $60 |
| S3 (raw records) | $2 | $8 | $15 |
| ECS (API) | $30 | $30 | $60 |
| Redis (shared) | included | included | included |
| **Total** | **~$79/mo** | **~$123/mo** | **~$245/mo** |

ROI justification: visibility into AI spend typically identifies 15-30% optimization opportunities (model right-sizing, idle system decommission, anomaly detection). For an org spending $15K/month on Bedrock, the $79-245/month metering cost pays for itself many times over.
