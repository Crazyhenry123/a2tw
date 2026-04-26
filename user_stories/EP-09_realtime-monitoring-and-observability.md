# EP-09: Real-time Monitoring and Observability

> Mapped to: User Requirement #10

---

## US-0901: User Resource Status Overview Dashboard

**Role:** End User
**Story:** As an enterprise employee, I want a real-time dashboard to view the current status of all my resources, so that I can quickly detect and respond to anomalies.

### Acceptance Criteria

1. The dashboard includes the following information modules:
   - **AWS Account Resources**: credential status (valid/expired), resource usage summary
   - **AI Assistant Status**: online/offline/error status for each assistant
   - **MOB Status**: running/idle/error status for each team
   - **Deployed AI Systems**: runtime status, last invocation time, health score
   - **Cost Overview**: daily/monthly token consumption and estimated costs
2. Dashboard data auto-refreshes (default interval 15 seconds, configurable).
3. Anomalous states use prominent color coding (red/orange) and are pinned to the top.
4. Clicking any module navigates to the corresponding detail page.

---

## US-0902: Deployed AI System Runtime Monitoring

**Role:** End User
**Story:** As an enterprise employee, I want to monitor each deployed AI system's operational status in real-time, so that I can understand whether the system is functioning properly.

### Acceptance Criteria

1. Each AI system's monitoring page displays:
   - **Runtime Status**: healthy / degraded / fault
   - **Performance Metrics**: average response time, P95/P99 latency, throughput (requests/minute)
   - **Error Information**: recent error list, error classification statistics
   - **Call Trace**: Agent call chain trace from the most recent execution
   - **Token Usage**: token consumption trend chart by Agent dimension
2. Metrics are displayed as time-series charts, with selectable time ranges (last 1h/6h/24h/7d).
3. Anomalous metrics are automatically highlighted with alert indicators.

---

## US-0903: Real-time Alert Notifications

**Role:** End User
**Story:** As an enterprise employee, I want to receive timely alert notifications when resources are abnormal or systems fail, so that I can intervene quickly.

### Acceptance Criteria

1. Alert trigger conditions (customizable thresholds):
   - AI system error rate exceeds threshold
   - Agent response latency exceeds threshold
   - AWS credentials are about to expire or have expired
   - Token usage approaches or exceeds budget limit
   - System consecutive failure count exceeds threshold
2. Alert notification channels: in-app notification (required) + email / Webhook (optional).
3. Alert details include: trigger time, trigger condition, current value, recommended action.
4. Support alert silencing (no repeated notifications within a specified time period).
5. Alert history is queryable, with filtering by time and severity level.

---

## US-0904: AWS Account Resource Status Monitoring

**Role:** End User
**Story:** As an enterprise employee, I want to view the usage status of my AWS account resources in real-time, so that I can manage my cloud resources.

### Acceptance Criteria

1. Display the following AWS resource statuses:
   - S3: storage usage and object count per bucket
   - Bedrock: model invocation count, token consumption
   - Other integrated resource statuses and usage
2. Credential status monitoring: remaining validity days, reminders starting 7 days before expiration.
3. Resource usage trend charts (last 7 days / 30 days).

---

## US-0905: Automated Rollback on Health Degradation

**Role:** End User
**Story:** As an enterprise employee, I want the system to automatically roll back a deployed AI system to its previous healthy version when health degrades below a threshold, so that production reliability is maintained without manual intervention.

### Acceptance Criteria

1. Users can configure a health degradation threshold per deployment (e.g., error rate > 20% sustained for 5 minutes) that triggers an automatic rollback.
2. When the threshold is breached, the system automatically rolls back the deployment to the most recent version that had a healthy status, with no manual intervention required.
3. The user is notified immediately (in-app notification + configured alert channels) when an auto-rollback is triggered, including the reason, the threshold that was breached, and the version rolled back to.
4. Auto-rollback can be enabled or disabled per deployment; it is disabled by default and must be explicitly opted into.
5. All auto-rollback events are recorded in the deployment audit log with timestamp, trigger condition, source version, and rollback target version.
