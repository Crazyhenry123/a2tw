# AI Agent Production System - User Story Index

> Based on the Amazon AIDLC paradigm, leveraging AWS Bedrock + AgentCore

---

## User-Side Epics

| Epic | Name | Stories | Mapped Requirement |
|------|------|---------|-------------------|
| [EP-00](EP-00_onboarding-and-first-run.md) | Onboarding and First-Run Experience | 3 | Cross-cutting |
| [EP-01](EP-01_user-identity-and-profile.md) | User Identity and Profile | 3 | User Req #1 |
| [EP-02](EP-02_aws-credentials-and-resource-discovery.md) | AWS Credentials and Resource Discovery | 4 | User Req #2 |
| [EP-03](EP-03_personal-ai-assistant-management.md) | Personal AI Assistant Management | 6 | User Req #3, #4 |
| [EP-04](EP-04_mob-team-configuration.md) | MOB Team Configuration | 5 | User Req #5 |
| [EP-05](EP-05_workspace-management.md) | Workspace Management | 5 | User Req #6 |
| [EP-06](EP-06_ai-system-generation-expert-agent.md) | AI System Generation Expert Agent | 6 | User Req #7 |
| [EP-07](EP-07_safety-guardrails.md) | Safety Guardrails | 4 | User Req #8 |
| [EP-08](EP-08_ui-and-visualization.md) | UI and Visualization Experience | 4 | User Req #9, #11 |
| [EP-09](EP-09_realtime-monitoring-and-observability.md) | Real-time Monitoring and Observability | 5 | User Req #10 |
| [EP-10](EP-10_logging-and-debugging.md) | Logging and Debugging | 4 | User Req #12 |

## Admin-Side Epics

| Epic | Name | Stories | Mapped Requirement |
|------|------|---------|-------------------|
| [EP-11](EP-11_rbac-permission-management.md) | RBAC Permission Management | 5 | Admin Req #1 |
| [EP-12](EP-12_skill-and-knowledge-base-distribution.md) | Skill and Knowledge Base Distribution | 4 | Admin Req #2 |
| [EP-13](EP-13_resource-usage-monitoring-dashboard.md) | Resource Usage Monitoring Dashboard | 4 | Admin Req #3 |
| [EP-14](EP-14_aws-permission-management.md) | AWS Permission Management | 4 | Admin Req #4 |
| [EP-15](EP-15_security-scanning-and-notifications.md) | Security Scanning and Notifications | 4 | Admin Req #5 |
| [EP-16](EP-16_multi-tenancy-and-data-isolation.md) | Multi-Tenancy and Data Isolation | 3 | Cross-cutting Security |
| [EP-17](EP-17_collaboration-and-sharing.md) | Collaboration and Sharing | 3 | Cross-cutting Collaboration |

---

## Summary

- **Total Epics**: 18 (11 user-side + 7 admin-side)
- **Total User Stories**: 70
- **Requirement Coverage**: 100% (all 12 user requirements + 5 admin requirements fully covered)

## User Story Numbering Convention

- Format: `US-XXYY`
- `XX`: Epic number (00-17)
- `YY`: Sequence number within the Epic (01-99)
- Example: `US-0602` = Epic 06, Story 2

## Core Concept Reference

| Concept | Description |
|---------|-------------|
| Agent | A single AI assistant role with specific Skills and Harness configuration |
| MOB | Multi-agent Organization Block — a multi-Agent collaboration group (AIDLC concept) |
| Workspace | A top-level container organizing multiple MOBs and global resources |
| Skill | An executable capability module for an Agent |
| Harness | Behavioral constraint / error correction mechanism configuration |
| Guardrail | Safety fence — input/output filtering and behavioral restrictions |
| AgentCore | Amazon AgentCore — the cloud platform for AI system deployment and runtime |
