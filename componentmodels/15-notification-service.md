# Component Model: Notification Service

## 1. Overview

Cross-cutting service that delivers notifications to users and administrators across multiple channels: in-app notifications, email, and webhooks. Handles notification routing, delivery, read tracking, and preference management.

## 2. Mapped User Stories

This service is referenced across nearly all epics wherever notifications appear:
- US-0903 (alert notifications), US-1102 (quota warnings), US-0305/US-1204 (approval notifications), US-1502 (security alerts), US-1503 (admin private messages), and many others.

## 3. Responsibilities

1. **Notification Routing**: receive events and route to appropriate channels based on user preferences.
2. **In-App Notifications**: store and serve notification feed for the UI notification center.
3. **Email Delivery**: send emails via Amazon SES.
4. **Webhook Delivery**: POST to user-configured webhook URLs.
5. **Private Messaging**: admin-to-user direct messages with read tracking.
6. **Preference Management**: let users configure which channels receive which notification types.
7. **Delivery Tracking**: track delivery status and read/unread state.

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| Database | DynamoDB — notification records (high write throughput) |
| Email | Amazon SES |
| Event Source | EventBridge — subscribes to notification-worthy events |
| Real-time Push | EventBridge → BFF WebSocket → Browser |
| Template Engine | Jinja2 — email and message templates |

## 5. API Surface

| Method | Path | Description |
|--------|------|-------------|
| GET | /api/v1/notifications | List user's notifications (paginated) |
| GET | /api/v1/notifications/unread-count | Get unread count |
| PUT | /api/v1/notifications/:id/read | Mark as read |
| PUT | /api/v1/notifications/read-all | Mark all as read |
| GET | /api/v1/notifications/preferences | Get notification preferences |
| PUT | /api/v1/notifications/preferences | Update preferences |
| POST | /api/v1/admin/messages | Send private message to user (admin) |
| GET | /api/v1/admin/messages | List sent messages with read status |

## 6. Notification Categories & Default Channels

| Category | Examples | In-App | Email | Webhook |
|----------|---------|--------|-------|---------|
| Alert | System error, credential expiring | Always | Default on | Optional |
| Approval | Skill submitted/approved/rejected | Always | Default on | Off |
| Quota | 80%/90%/100% usage | Always | Default off | Off |
| Deployment | Build complete, deploy success/fail | Always | Default on | Optional |
| Security | Scan finding, admin message | Always | Always | Off |
| System | Profile change, role change | Always | Default off | Off |

## 7. Data Model

```
Notification {
  user_id: UUID (PK)
  id: UUID (SK)
  category: Enum
  title: String
  body: Text
  action_url: String?     // Deep link into the portal
  is_read: Boolean
  channels_delivered: String[]  // ["in_app", "email"]
  source_event: String    // Original EventBridge event type
  created_at: Timestamp
  ttl: Timestamp          // DynamoDB TTL for auto-cleanup (90 days)
}

AdminMessage {
  id: UUID (PK)
  from_admin_id: UUID
  to_user_id: UUID
  subject: String
  body: Text
  remediation_deadline: Date?
  is_read: Boolean
  issue_resolved: Boolean
  created_at: Timestamp
}
```

## 8. Event Subscriptions

The service subscribes to EventBridge events via a dedicated rule:

```
EventBridge Rule: "notification-router"
Source: all platform services
Detail-type patterns:
  - AlertTriggered, AlertResolved
  - SkillApproved, SkillRejected, SkillSubmittedForApproval
  - QuotaExceeded
  - DeploymentSucceeded, DeploymentFailed
  - SecurityScanFinding
  - RoleChanged
  - CredentialExpiringSoon
```

## 9. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 0.25 vCPU / 0.5GB |
| Min / Max tasks | 2 / 4 |
| SES | Production access, verified domain |
