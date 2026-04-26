# Event Bus & Integration Patterns

## 1. Overview

Amazon EventBridge serves as the central nervous system of the platform. All significant state changes are published as events, enabling loose coupling between services, reliable async workflows, and a single subscription point for cross-cutting concerns (audit, notifications, monitoring).

## 2. EventBridge Configuration

| Setting | Value |
|---------|-------|
| Bus Name | `agent2theworld` (custom bus) |
| Schema Registry | Enabled — auto-discovers event schemas |
| Archive | Enabled — replay events for debugging |
| DLQ | SQS dead-letter queue per rule |

## 3. Event Envelope Format

All events follow a standardized envelope:

```json
{
  "source": "a2tw.agent-management",
  "detail-type": "AgentCreated",
  "detail": {
    "event_id": "evt-uuid",
    "timestamp": "2026-04-11T10:30:00Z",
    "user_id": "user-uuid",
    "resource_type": "agent",
    "resource_id": "agent-uuid",
    "payload": {
      "name": "Data Analyst Bot",
      "role_type": "data_analyst",
      "model_id": "anthropic.claude-sonnet-4-6-v1"
    },
    "metadata": {
      "request_id": "req-uuid",
      "source_ip": "10.0.10.5"
    }
  }
}
```

### Source Naming Convention

`a2tw.{service-name}` — e.g., `a2tw.identity`, `a2tw.credential`, `a2tw.deployment`

### Detail-Type Convention

`{Entity}{Action}` in PascalCase — e.g., `AgentCreated`, `SkillApproved`, `DeploymentFailed`

## 4. Complete Event Catalog

### Identity & Access Service
| Event | Description |
|-------|-------------|
| `UserCreated` | New user registered via SSO |
| `RoleChanged` | User's role updated |
| `QuotaExceeded` | User hit quota threshold (80%/90%/100%) |
| `PermissionAuditGenerated` | Audit report generated |

### Credential & Resource Service
| Event | Description |
|-------|-------------|
| `CredentialStored` | New AWS credential saved |
| `CredentialRotated` | Credential updated |
| `CredentialDeleted` | Credential removed |
| `CredentialExpiringSoon` | Credential expires in <7 days |
| `ResourceScanRequested` | User requested resource scan |
| `ResourceScanCompleted` | Scan finished with results |

### Agent Management Service
| Event | Description |
|-------|-------------|
| `AgentCreated` | New agent created |
| `AgentUpdated` | Agent configuration changed |
| `AgentDeleted` | Agent removed |
| `AgentSkillsChanged` | Skills added/removed from agent |
| `AgentStatusChanged` | Agent status transitioned |

### Skill Registry Service
| Event | Description |
|-------|-------------|
| `SkillSubmittedForApproval` | Custom skill submitted for review |
| `SkillApproved` | Admin approved custom skill |
| `SkillRejected` | Admin rejected custom skill |
| `SkillPublished` | Org-level skill published |
| `SkillDelisted` | Org-level skill removed |

### MOB Orchestration Service
| Event | Description |
|-------|-------------|
| `MOBCreated` | New MOB team created |
| `MOBUpdated` | MOB configuration changed |
| `MOBDeleted` | MOB removed |
| `MOBMemberChanged` | Agents added/removed from MOB |

### Workspace Service
| Event | Description |
|-------|-------------|
| `WorkspaceCreated` | New workspace created |
| `WorkspaceUpdated` | Workspace configuration changed |
| `WorkspaceDeleted` | Workspace removed |
| `ObservabilityConfigChanged` | Alert rules or monitoring config updated |

### System Generator Service
| Event | Description |
|-------|-------------|
| `GenerationStarted` | Expert agent session started |
| `GenerationProgress` | Generation phase progress update |
| `ProposalReady` | System proposal generated |
| `ProposalConfirmed` | User confirmed proposal |
| `BuildRequested` | Build pipeline triggered |

### Deployment & Runtime Service
| Event | Description |
|-------|-------------|
| `BuildStarted` | Build pipeline began |
| `BuildStepCompleted` | Individual build step finished |
| `BuildFailed` | Build pipeline failed |
| `DeploymentSucceeded` | System deployed to AgentCore |
| `DeploymentFailed` | AgentCore deployment failed |
| `DeploymentRolledBack` | Version rollback executed |
| `DeploymentStopped` | System stopped |

### Guardrail Service
| Event | Description |
|-------|-------------|
| `GuardrailViolation` | Guardrail rule triggered |
| `AgentAutoPaused` | Agent paused due to violation threshold |
| `GuardrailTemplatePublished` | Org template published |

### Knowledge Base Service
| Event | Description |
|-------|-------------|
| `KnowledgeBaseCreated` | New KB created |
| `KnowledgeBaseIndexed` | Indexing completed |
| `KnowledgeBasePublished` | Org KB published |

### Monitoring & Alerting Service
| Event | Description |
|-------|-------------|
| `AlertTriggered` | Metric threshold breached |
| `AlertResolved` | Metric returned to normal |
| `HealthScoreChanged` | System health score changed |

### Logging & Tracing Service
| Event | Description |
|-------|-------------|
| `HighFrequencyError` | Error rate spike detected |

### Admin & Governance Service
| Event | Description |
|-------|-------------|
| `SecurityScanCompleted` | Periodic security scan finished |
| `SecurityScanFinding` | High-risk finding detected |
| `ComplianceScoreChanged` | User compliance score updated |
| `PermissionRequestSubmitted` | User requested permission change |
| `PermissionChangeApplied` | Admin applied permission change |

## 5. EventBridge Rules

### Rule 1: Audit Trail (catch-all)
```
Pattern: { "source": [{ "prefix": "a2tw." }] }
Target: Audit Service (SQS queue)
```

### Rule 2: Notification Router
```
Pattern: {
  "detail-type": [
    "AlertTriggered", "AlertResolved",
    "SkillApproved", "SkillRejected", "SkillSubmittedForApproval",
    "QuotaExceeded",
    "DeploymentSucceeded", "DeploymentFailed",
    "SecurityScanFinding",
    "RoleChanged",
    "CredentialExpiringSoon",
    "AgentAutoPaused"
  ]
}
Target: Notification Service (SQS queue)
```

### Rule 3: Real-time Dashboard
```
Pattern: {
  "detail-type": [
    "AgentStatusChanged", "DeploymentSucceeded", "DeploymentFailed",
    "AlertTriggered", "AlertResolved", "HealthScoreChanged",
    "ResourceScanCompleted"
  ]
}
Target: BFF Service (via SQS → WebSocket push)
```

### Rule 4: Generation Progress
```
Pattern: {
  "detail-type": [
    "GenerationStarted", "GenerationProgress", "ProposalReady",
    "BuildStarted", "BuildStepCompleted", "BuildFailed",
    "DeploymentSucceeded", "DeploymentFailed"
  ]
}
Target: BFF Service (via SQS → WebSocket push, filtered by session/deployment ID)
```

### Rule 5: Monitoring Registration
```
Pattern: {
  "detail-type": ["DeploymentSucceeded", "DeploymentStopped", "DeploymentRolledBack"]
}
Target: Monitoring & Alerting Service (SQS queue)
```

## 6. Dead Letter Queue Strategy

Each EventBridge rule has a dedicated SQS DLQ. Failed events are:
1. Retained in DLQ for 14 days.
2. CloudWatch alarm on DLQ message count > 0.
3. Admin can inspect and replay from DLQ.
4. EventBridge Archive provides additional replay capability.

## 7. Integration Patterns Summary

| Pattern | Usage |
|---------|-------|
| **Event Notification** | State changes → EventBridge → multiple consumers |
| **Request-Response** | Sync API calls via HTTP/gRPC |
| **Async Command** | Long-running work → SQS → worker |
| **Saga / Orchestration** | Multi-step deployment → Step Functions |
| **CQRS (light)** | Write to Aurora, read from Redis/DynamoDB for dashboards |
| **Event Sourcing (partial)** | Audit Service captures all events as immutable log |

## 8. Idempotency

All event consumers must be idempotent. Strategy:
- Every event has a unique `event_id`.
- Consumers check `event_id` against a processed-events set (Redis or DynamoDB) before processing.
- DynamoDB conditional writes for audit/notification to prevent duplicates.
