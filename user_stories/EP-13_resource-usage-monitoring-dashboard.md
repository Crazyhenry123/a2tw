# EP-13: Resource Usage Monitoring Dashboard (Admin Portal)

> Mapped to: Administrator Requirement #3

---

## US-1301: Global Resource Usage Overview

**Role:** Administrator
**Story:** As a system administrator, I want clear charts to view resource usage across departments and employees, so that I can plan resources and control costs.

### Acceptance Criteria

1. The overview dashboard displays:
   - Organization-wide token consumption total (daily/weekly/monthly trend chart)
   - Organization-wide AgentCore resource usage (CPU/memory/invocation count)
   - Active user count and active AI system count
   - Cost summary (by day/week/month)
2. Support drill-down by department/team dimension.
3. Chart types: line chart (trends), bar chart (comparisons), pie chart (proportions), heatmap (activity).
4. Data latency does not exceed 5 minutes.

---

## US-1302: Department-Level Resource Usage Details

**Role:** Administrator
**Story:** As a system administrator, I want to view resource usage details for each department, so that I can identify anomalous usage and optimize resource allocation.

### Acceptance Criteria

1. Department detail page displays:
   - Resource usage ranking of users within the department
   - Department token consumption trends (categorized by model)
   - Department AgentCore invocation trends
   - Runtime statistics for each AI system within the department
2. Support comparison view with other departments.
3. Anomalous usage is automatically flagged (e.g., a user's usage suddenly spikes 500%).
4. Support setting department-level budget caps and alert thresholds.

---

## US-1303: Employee-Level Resource Usage Details

**Role:** Administrator
**Story:** As a system administrator, I want to view individual employee resource usage details for granular management.

### Acceptance Criteria

1. Employee detail page displays:
   - Employee's owned Workspace / MOB / Agent / AI System inventory
   - Token consumption breakdown per resource
   - Quota usage progress
   - Recent activity log summary
2. Support time range selection (last 7 days / 30 days / custom).
3. Administrators can directly adjust the user's resource quotas.

---

## US-1304: Usage Report Export

**Role:** Administrator
**Story:** As a system administrator, I want to export resource usage reports for cost accounting and management reporting.

### Acceptance Criteria

1. Support generating the following reports:
   - Monthly resource usage summary report
   - Department cost allocation report
   - User activity report
   - Model usage distribution report
2. Report formats support PDF and CSV.
3. Support scheduled automatic generation and delivery to specified email addresses.
4. Reports include year-over-year and month-over-month growth data.
