# RBAC User Stories Index

## Overview

This document indexes all user stories for the 3-layered RBAC system of the Agent2TheWorld enterprise agentic AI platform. Stories are organized by role and grouped by functional domain.

**Roles:**
- **Global Admin** (role level 0) — Enterprise-wide governance, compliance, and resource authorization
- **Department Admin** (role level 1) — Department-scoped resource management, member oversight, and curation
- **Normal User** (role level 2) — AI system building, workspace management, and self-service operations

**Priority Definitions:**
- **P0 — Must Have**: Core RBAC functionality, without which the system cannot enforce access control
- **P1 — Should Have**: Important for enterprise readiness but system functions without them
- **P2 — Nice to Have**: Enhances usability and operational efficiency

**Story ID Convention:** `{ROLE}-{DOMAIN}-{SEQ}` where ROLE = GA/DA/NU, DOMAIN = abbreviated functional area

---

## Story Files

| File | Role | Domain | Stories |
|------|------|--------|---------|
| [01-global-admin-guardrails.md](01-global-admin-guardrails.md) | Global Admin | Guardrails & Safety | GA-GR-001 to GA-GR-005 |
| [02-global-admin-audit.md](02-global-admin-audit.md) | Global Admin | Audit & SIEM | GA-AU-001 to GA-AU-005 |
| [03-global-admin-user-mgmt.md](03-global-admin-user-mgmt.md) | Global Admin | User Management | GA-UM-001 to GA-UM-006 |
| [04-global-admin-catalog.md](04-global-admin-catalog.md) | Global Admin | Resource Catalog | GA-RC-001 to GA-RC-006 |
| [05-global-admin-roles.md](05-global-admin-roles.md) | Global Admin | Role & Permission Mgmt | GA-RP-001 to GA-RP-005 |
| [06-global-admin-quotas.md](06-global-admin-quotas.md) | Global Admin | Quota Management | GA-QM-001 to GA-QM-005 |
| [07-dept-admin-resources.md](07-dept-admin-resources.md) | Dept Admin | Resource Curation | DA-RS-001 to DA-RS-005 |
| [08-dept-admin-members.md](08-dept-admin-members.md) | Dept Admin | Member Management | DA-MM-001 to DA-MM-005 |
| [09-dept-admin-publishing.md](09-dept-admin-publishing.md) | Dept Admin | Publishing & Approval | DA-PA-001 to DA-PA-006 |
| [10-dept-admin-quotas.md](10-dept-admin-quotas.md) | Dept Admin | Dept Quota Management | DA-QM-001 to DA-QM-004 |
| [11-normal-user-workspace.md](11-normal-user-workspace.md) | Normal User | Workspace & Work Units | NU-WS-001 to NU-WS-006 |
| [12-normal-user-assistant.md](12-normal-user-assistant.md) | Normal User | Virtual Assistant | NU-VA-001 to NU-VA-006 |
| [13-normal-user-system-gen.md](13-normal-user-system-gen.md) | Normal User | AI System Generation | NU-SG-001 to NU-SG-005 |
| [14-normal-user-observability.md](14-normal-user-observability.md) | Normal User | Logs & Observability | NU-OB-001 to NU-OB-005 |
| [15-normal-user-resources.md](15-normal-user-resources.md) | Normal User | Resource Access | NU-RA-001 to NU-RA-005 |
| [16-cross-cutting.md](16-cross-cutting.md) | All Roles | Cross-Cutting Concerns | CC-001 to CC-006 |

**Total: 88 user stories**
