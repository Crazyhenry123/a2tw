# EP-15: Security Scanning and Notifications

> Mapped to: Administrator Requirement #5

---

## US-1501: Periodic Security Configuration Scanning

**Role:** Administrator
**Story:** As a system administrator, I want the system to periodically and automatically scan each user's Harness and security configurations, so that potential security risks are detected promptly.

### Acceptance Criteria

1. Scan scope covers:
   - Agent Harness configurations (whether necessary behavioral boundaries are set)
   - MOB Harness configurations (whether error correction mechanisms are complete)
   - Safety guardrail configurations (whether necessary input/output filtering is enabled)
   - Tool sandbox configurations (whether network and file system permissions are too broad)
   - AWS credential status (whether expired, whether permissions are excessive)
2. Scan frequency is configurable (default daily, can be changed to weekly or manual trigger).
3. Scan results are classified by risk level: High Risk / Medium Risk / Low Risk / Compliant.
4. Each scan generates a scan report with historical records retained.

---

## US-1502: Suspicious Finding Alerts and Notifications

**Role:** Administrator
**Story:** As a system administrator, I want to receive timely alert notifications when scans detect suspicious configurations, so that I can respond quickly to security risks.

### Acceptance Criteria

1. High-risk findings immediately notify the administrator (in-app notification + email).
2. Medium/low-risk findings are summarized in the daily scan report.
3. Alert notifications include:
   - Affected user and resource
   - Risk description and potential impact
   - Recommended remediation measures
   - Quick action entry point (navigate to the corresponding configuration page)
4. Administrators can mark alerts as: resolved / ignored / in progress.
5. Unresolved high-risk alerts are automatically reminded every 24 hours.

---

## US-1503: Send Private Messages with Correction Recommendations to Users

**Role:** Administrator
**Story:** As a system administrator, I want to send private messages with security correction recommendations to users via in-app messaging, so that users are guided to fix security issues in their configurations.

### Acceptance Criteria

1. Administrators can send private messages directly from the alert detail page to the corresponding user.
2. Message templates automatically include:
   - Problem description (which resource's configuration has an issue)
   - Risk explanation (potential consequences of not fixing)
   - Remediation steps (specific action instructions)
   - Remediation deadline
3. Messages support custom content editing before sending.
4. Users receive message notifications via in-app notification and email.
5. Administrators can track whether messages have been read and whether issues have been resolved.

---

## US-1504: Security Compliance Score

**Role:** Administrator
**Story:** As a system administrator, I want each user and department to have a security compliance score, so that I can quickly assess overall security posture.

### Acceptance Criteria

1. Security score is calculated as a weighted aggregate across the following dimensions:
   - Harness configuration completeness (25%)
   - Safety guardrail enablement rate (25%)
   - AWS credential management compliance (20%)
   - Historical security incident count (15%)
   - Security issue remediation timeliness (15%)
2. Score range: 0-100, labeled as: Excellent (>90) / Good (70-90) / Needs Improvement (50-70) / High Risk (<50).
3. Scores are viewable by user and department dimensions.
4. Score trend charts (last 30 days / 90 days).
5. Low-scoring users are automatically added to the priority monitoring list.
