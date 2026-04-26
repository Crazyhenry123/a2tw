# EP-03: Personal AI Assistant Management

> Mapped to: User Requirements #3, #4

---

## US-0301: Create Personal AI Assistant Roles

**Role:** End User
**Story:** As an enterprise employee, I want to create personal AI assistants with different roles (e.g., Data Analyst, Software Engineer, Test Engineer, Business Analyst) based on my available resources, so that they can help me complete specific work tasks.

### Acceptance Criteria

1. Provide a role creation wizard with the following steps:
   - Select a role template (predefined roles) or create a custom role
   - Fill in role name, description, scope of responsibilities
   - Select a foundation model (from available Bedrock models resolved in EP-02)
2. Predefined role templates include at minimum: Data Analyst, Software Engineer, Test Engineer, Business Analyst.
3. Each role template comes with default system prompts, recommended Skills, and recommended tool sets.
4. After successful creation, the role appears in the "My Assistants" list with a "Ready" status.

---

## US-0302: Configure Skills for AI Assistants

**Role:** End User
**Story:** As an enterprise employee, I want to configure specific Skills for each AI assistant, so that the assistant can execute specific types of work tasks.

### Acceptance Criteria

1. Provide a Skill marketplace displaying all available Skills (system-preset + admin-distributed + user-custom approved).
2. Skill list includes: Skill name, description, category, compatible role types, source (system/organization/personal).
3. Users can add/remove Skills for each AI assistant.
4. Skill configuration changes take effect in real-time without rebuilding the assistant.
5. The system performs compatibility checks on Skill combinations and provides warnings for incompatible combinations.

---

## US-0303: Configure AI Assistant Harness Settings

**Role:** End User
**Story:** As an enterprise employee, I want to set Harness (behavioral constraints) for each AI assistant — including input/output specifications, tool call failure handling mechanisms, etc. — so that the assistant's behavior is controllable and stable.

### Acceptance Criteria

1. The Harness configuration interface includes the following configurable items:
   - **Input Specifications**: input format validation rules, max input length, required fields
   - **Output Specifications**: output format templates (JSON/Markdown/plain text), max output length, required fields
   - **Tool Call Failure Handling**: retry count, retry interval, fallback strategy (skip/alternative tool/human intervention)
   - **Timeout Settings**: single-step execution timeout, total task timeout
   - **Behavioral Boundaries**: list of prohibited operations, resource access whitelist
2. Provide "Basic" and "Advanced" configuration modes — Basic mode only shows common options.
3. Support saving and reusing Harness configuration templates.
4. Configuration changes require confirmation before taking effect to prevent accidental changes.

---

## US-0304: Create Custom Skills

**Role:** End User
**Story:** As an enterprise employee, I want to create custom Skills to meet my unique business needs.

### Acceptance Criteria

1. Provide a Skill creation form including:
   - Skill name, description
   - Skill type (tool invocation / knowledge retrieval / code execution / composite)
   - Skill definition (API configuration / code snippet / prompt template)
   - Input/output Schema (JSON Schema format)
   - Test cases (at least one)
2. After creation, the Skill status is "Pending Approval."
3. Users can edit and test custom Skills before approval.
4. Skills support version management — each modification generates a new version.

---

## US-0305: Custom Skill Approval Workflow

**Role:** End User / Administrator
**Story:** As an enterprise employee, I want my custom Skills to be usable with my AI assistants after admin approval; as an administrator, I need to review Skill security and compliance before deciding whether to approve.

### Acceptance Criteria

1. After a user submits a Skill for approval, the associated administrator receives an approval notification.
2. The admin approval interface displays: Skill definition details, test case results, security scan results.
3. Administrators can approve, reject, or request modifications, with attached review comments.
4. After approval, the Skill status changes to "Approved" and the user can immediately assign it to AI assistants.
5. After rejection, the user receives a rejection reason notification and can modify and resubmit.

---

## US-0306: View and Manage AI Assistant List

**Role:** End User
**Story:** As an enterprise employee, I want to view and manage all my created AI assistants in a unified view for quick overview and operations.

### Acceptance Criteria

1. The "My Assistants" page displays all created assistants in card or list format.
2. Each assistant card shows: name, role type, foundation model, number of configured Skills, status (Ready/Running/Error).
3. Support operations: edit, duplicate, delete, enable/disable.
4. Support filtering by role type and status.
5. Deleting an assistant requires secondary confirmation and is irreversible.
