# EP-07: Safety Guardrails

> Mapped to: User Requirement #8

---

## US-0701: Configure Input Safety Guardrails for Models

**Role:** End User
**Story:** As an enterprise employee, I want to configure input safety guardrails for models used in AI systems, so that non-compliant input content is filtered to ensure compliance with enterprise standards.

### Acceptance Criteria

1. Input guardrails support the following configurable rules:
   - **Content Filtering**: block sensitive words, PII (Personally Identifiable Information) detection and masking
   - **Topic Restrictions**: configure allowed/prohibited conversation topics
   - **Injection Protection**: detect and block prompt injection attacks
   - **Length Limits**: restrict maximum input length per request
2. When a guardrail is triggered, a standardized rejection message is returned without exposing internal rule details.
3. All blocked inputs are recorded in the audit log.
4. Support using Amazon Bedrock Guardrails native features or custom rules.

---

## US-0702: Configure Output Safety Guardrails for Models

**Role:** End User
**Story:** As an enterprise employee, I want to configure output safety guardrails for models used in AI systems, so that model output content is safe and compliant.

### Acceptance Criteria

1. Output guardrails support the following configurable rules:
   - **Content Review**: automatically detect harmful content, biased content, misinformation
   - **Format Compliance**: ensure output conforms to predefined format standards
   - **Data Leakage Prevention**: prevent output from containing internal sensitive data
   - **Citation Compliance**: require source attribution when referencing external information
2. Non-compliant output is blocked and the system automatically requests the model to regenerate (max 3 retries).
3. After multiple retry failures, a human review workflow is triggered.

---

## US-0703: Configure Behavioral Safety Guardrails for Agents

**Role:** End User
**Story:** As an enterprise employee, I want to configure behavioral safety guardrails for Agents, so that Agent behavior boundaries are restricted during tool invocations and resource access.

### Acceptance Criteria

1. Behavioral guardrails support the following configurations:
   - **Tool Invocation Whitelist**: only allow invocation of authorized tools
   - **Resource Access Scope**: restrict Agent access to specific S3 paths, database tables, etc.
   - **Rate Limiting**: maximum invocation count per time unit
   - **Cost Limits**: maximum token consumption / cost cap per task
   - **Sensitive Operation Approval**: specific operations (e.g., data deletion, email sending) require human confirmation
2. Guardrail violations immediately block the operation and record the event.
3. When cumulative violation count reaches a threshold, the Agent is automatically paused and both user and administrator are notified.

---

## US-0704: Safety Guardrail Template Management

**Role:** End User / Administrator
**Story:** As a user or administrator, I want to create and manage safety guardrail templates, so that the same security policies can be reused across multiple Agents and systems.

### Acceptance Criteria

1. Support creating guardrail templates containing combined configurations for input/output/behavioral guardrails.
2. Administrators can create organization-level mandatory guardrail templates (users cannot bypass or reduce their strength).
3. Users can create personal guardrail templates that layer additional rules on top of organization-level templates.
4. Guardrail templates support version management.
5. Display how many Agents/systems reference each template.
