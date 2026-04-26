# Frontend Implementation Plan — Agent2TheWorld Web UI

**Last updated**: 2026-04-12

## Status Summary

### COMPLETED
- [x] **User Portal** — 20 pages, 18 API hook modules, design system, dark/light theme
- [x] **Expert Agent** — real Strands SDK + Bedrock Opus, SSE streaming, markdown rendering
- [x] **Workspace** — unified layout with inline chat + sidebar config/MOBs/proposal/memory
- [x] **Memory System** — per-workspace + global, LLM extraction, size-based limits (100MB/10MB), admin quotas
- [x] **Backend** — 8 services deployed, 100/100 tests, all CRUD working

### REMAINING FOR MVP
- [ ] **Admin Portal** — user/role/quota management, usage analytics, skill approval, security
- [ ] **Dashboard** — Recharts time-series, metric aggregation
- [ ] **Architecture Visualization** — React Flow graph in workspace proposal panel

---

## Architecture

```
frontend/packages/
├── design-system/     ← Shared (done)
├── api-client/        ← Shared hooks (done, 18 modules)
├── user-portal/       ← User SPA (done, 20 pages)
└── admin-portal/      ← Admin SPA (TO BUILD)
```

---

## User Portal Routes (DONE)

| Route | Status | Description |
|-------|--------|-------------|
| `/login` | Done | Email + password login |
| `/dashboard` | Done (basic) | Overview cards, recent resources |
| `/profile` | Done | View/edit profile |
| `/credentials` | Done | AWS creds, resource discovery, Bedrock catalog |
| `/assistants` | Done | Agent list, create wizard, detail with skills/harness |
| `/assistants/new` | Done | 3-step template wizard |
| `/assistants/:id` | Done | Tabs: overview, skills, harness |
| `/teams` | Done | MOB list |
| `/teams/new` | Done | 3-step create wizard |
| `/teams/:id` | Done | Detail with member management |
| `/workspaces` | Done | Workspace list |
| `/workspaces/new` | Done | Create form |
| `/workspaces/:id` | Done | Integrated chat + sidebar (Expert Agent, MOBs, proposal, memory) |
| `/guardrails` | Done | CRUD + evaluate + scan tabs |
| `/costs` | Done | Summary, model breakdown, budgets |
| `/logs` | Done | Audit event table |
| `/notifications` | Done | List with mark read |
| `/memory` | Done | Global memory viewer |

---

## Admin Portal (TO BUILD)

### Routes

| Route | Epic | APIs | Description |
|-------|------|------|-------------|
| `/admin/login` | — | `POST /auth/dev-login` | Admin login (role_level <= 1) |
| `/admin/dashboard` | EP-13 | Usage + cost APIs | Org overview with charts |
| `/admin/users` | EP-11 | `GET /admin/users`, `PATCH /admin/users/:id/role`, `PATCH /admin/users/:id/status` | User list, role assign, status toggle |
| `/admin/roles` | EP-11 | `GET/POST/PATCH/DELETE /admin/roles` | Role CRUD |
| `/admin/quotas` | EP-11 | `GET/POST/PATCH /admin/quotas` | Quota template management |
| `/admin/skills` | EP-12 | `POST /skills/:id/approve`, `POST /skills/:id/reject` | Skill approval queue |
| `/admin/usage` | EP-13 | `GET /usage/analytics` | Usage analytics |
| `/admin/cost` | EP-13 | `GET /cost/summary`, budgets | Cost management |
| `/admin/security` | EP-15 | Audit + security APIs | Audit events, compliance |
| `/admin/memory-quotas` | — | `GET/PUT/DELETE /memory/admin/quotas` | Department memory limits |

### Implementation
- Separate Vite SPA sharing `@a2tw/design-system` and `@a2tw/api-client`
- Admin-specific AppShell with admin sidebar nav
- All pages require `role_level <= 1`

---

## Tech Stack

| Layer | Choice |
|-------|--------|
| Framework | React 18 + TypeScript |
| Build | Vite |
| Routing | React Router v6 |
| Server State | TanStack Query v5 |
| Local State | Zustand |
| UI Kit | Ant Design 5 |
| Charts | Recharts (to add) |
| Graph Viz | React Flow (to add) |
| Markdown | react-markdown + remark-gfm |
| Real-time | SSE (EventSource) for Expert Agent streaming |
| Package Manager | pnpm workspaces |
