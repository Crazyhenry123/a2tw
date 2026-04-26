# EP-00: Onboarding and First-Run Experience

> Mapped to: User Requirement (Cross-cutting)

---

## US-0001: Guided Setup Wizard

**Role:** End User
**Story:** As a new enterprise employee, I want a step-by-step setup wizard after my first SSO login, so that I can quickly configure the platform and start building AI systems without needing external documentation.

### Acceptance Criteria

1. After the user's first SSO login, the system automatically launches a guided setup wizard with the following sequential steps:
   - **Step 1**: Configure AWS credentials (link to credential entry, validate connectivity)
   - **Step 2**: Discover AWS resources (trigger resource scan, display discovered resources)
   - **Step 3**: Create first Agent from a template (select from curated starter templates)
   - **Step 4**: Create first MOB (group the new Agent into a team)
   - **Step 5**: Create first Workspace (organize the MOB into a workspace)
2. Progress is automatically saved at each step; users can close the browser and resume from the last completed step on next login.
3. A "Skip Setup" option is available for experienced users, allowing them to bypass the wizard and access the platform directly.
4. Each step includes contextual help text explaining why the step matters and what it enables.
5. Upon completion, the user is presented with a summary of what was created and a link to their new Workspace.

### Technical Notes

- Wizard state is persisted in the user profile (e.g., `onboarding_status` field).
- Skipping the wizard sets a flag so it is not shown again on subsequent logins.

---

## US-0002: Empty State Guidance

**Role:** End User
**Story:** As an enterprise employee, I want every page to show contextual guidance when it has no content yet, so that I understand what the feature does and how to get started.

### Acceptance Criteria

1. Every primary page (Assistants, MOBs, Workspaces, Deployed AI Systems, Skills, Knowledge Bases) displays an empty state view when the user has zero items.
2. Each empty state includes:
   - A brief description of what the feature does and why it matters
   - An illustrative icon or graphic conveying the concept
   - A primary action button (e.g., "Create Your First Workspace") that initiates the creation flow
3. Empty state guidance disappears automatically once the user creates their first item on that page.
4. Empty state text is concise (no more than 3 sentences) and uses plain language accessible to non-technical users.

### Technical Notes

- Empty state components should be reusable across all list/grid pages.
- Content should be configurable per resource type without code changes.

---

## US-0003: Interactive Tutorial

**Role:** End User
**Story:** As an enterprise employee, I want an optional interactive walkthrough that guides me through creating and deploying my first AI system end-to-end, so that I can learn the platform by doing.

### Acceptance Criteria

1. The tutorial is accessible from the help menu or the onboarding wizard completion screen and can be started at any time.
2. The walkthrough guides the user step-by-step through the full lifecycle: create an Agent, form a MOB, configure a Workspace, generate an AI system proposal, and deploy it.
3. Each step features tooltips and highlight overlays pointing to the relevant UI elements, with explanations of what each action does.
4. Users can exit the tutorial at any point and resume from where they left off.
5. Upon completion, the user receives a confirmation message summarizing what they built and links to next steps (e.g., monitoring, iteration).
