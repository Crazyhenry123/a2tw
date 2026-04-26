# Component Model: Frontend Web Application

## 1. Overview

Two single-page applications (SPAs) — **User Portal** and **Admin Portal** — sharing a common design system and component library. Both are served as static assets via CloudFront and communicate with backend services exclusively through the API Gateway.

## 2. User Portal

### 2.1 Responsibility

Provide the end-user experience for managing profiles, credentials, Agents, Skills, MOBs, Workspaces, AI system generation, monitoring, and log viewing.

### 2.2 Mapped User Stories

| Module | Stories | Key Features |
|--------|---------|-------------|
| Profile | US-0101 – US-0103 | SSO callback, profile display/edit |
| Credentials | US-0201 – US-0204 | Credential form, resource browser, Bedrock model catalog |
| My Assistants | US-0301 – US-0306 | Agent CRUD, Skill picker, Harness configurator |
| My Teams | US-0401 – US-0405 | MOB wizard, knowledge base linker, Memory/sandbox config |
| Workspaces | US-0501 – US-0505 | Workspace CRUD, global Memory, validation, observability |
| System Studio | US-0601 – US-0605 | Expert Agent chat, proposal preview, architecture graph, deploy |
| Guardrails | US-0701 – US-0704 | Guardrail rule editor, template manager |
| Dashboard | US-0901 – US-0904 | Real-time status, resource monitoring, alerts |
| My Costs | US-0901 | Personal cost summary, breakdown by agent/model/workspace, trend, budget status, invocation log |
| Logs | US-1001 – US-1004 | Log search, tail mode, error aggregation |

### 2.3 Technology Stack

| Layer | Technology | Rationale |
|-------|-----------|-----------|
| Framework | React 18+ with TypeScript | Mature ecosystem, strong typing |
| Build | Vite | Fast HMR, optimized production builds |
| State | Zustand (local) + TanStack Query (server) | Minimal boilerplate, built-in cache invalidation |
| Routing | React Router v6 | Nested layouts match User → Workspace → MOB → Agent hierarchy |
| UI Kit | Ant Design 5 / custom design system | Enterprise-grade components, theme customization |
| Visualization | React Flow (architecture graphs) + Recharts (metrics charts) | Interactive node graphs + time-series charts |
| Animation | Framer Motion + Three.js (generation animation) | Smooth transitions + 3D particle effects for system generation |
| Real-time | WebSocket (via BFF) + EventSource (SSE fallback) | Live dashboard updates, generation progress streaming |
| Copilot Chat | Custom chat panel + markdown renderer | Always-available slide-out panel with streaming responses |
| i18n | react-intl | Multi-language support |

### 2.4 Key UI Modules

#### Architecture Graph Editor (System Studio)
- Built on React Flow with custom node types for Agent, MOB, Knowledge Base, Tool, Memory, Guardrail.
- Drag-and-drop topology editing.
- Live status overlay in runtime mode (node color = health).
- Export to PNG/SVG via html-to-image.

#### AI System Generation Animation (EP-08, US-0802)
- Four-phase animation pipeline: Analyze → Design → Build → Deploy.
- Particle system via Three.js for scanning/assembly effects.
- Overlaid real-time log panel (collapsible).
- "Skip Animation" button bypasses to result.

#### Platform Copilot Panel (New)
- Always-available slide-out panel on the right side, toggled via bottom-right button.
- Persists across page navigation — conversation continues as user moves between pages.
- Streams responses in real-time (SSE via BFF WebSocket).
- Action preview cards: before executing writes, shows structured preview with diff-style display.
- Inline deep links to referenced resources (agents, MOBs, workspaces).
- Context-aware greeting based on current page on first open.
- Passes `ui_context.current_page` to Copilot Service on every message for page-aware assistance.

#### Real-time Dashboard (EP-09)
- WebSocket subscription to metric streams.
- Recharts for time-series (latency, throughput, token usage).
- Color-coded status cards with auto-sort (errors first).
- Configurable refresh interval (15s default).

### 2.5 Routing Structure

```
/
├── /login                          # SSO callback
├── /profile                        # US-0102, US-0103
├── /credentials                    # US-0201 – US-0204
├── /assistants                     # US-0306 list
│   ├── /new                        # US-0301 create wizard
│   └── /:agentId                   # US-0302, US-0303 detail
│       ├── /skills                 # Skill picker
│       └── /harness                # Harness configurator
├── /teams                          # MOB list
│   ├── /new                        # US-0401 create wizard
│   └── /:mobId                     # US-0402 – US-0405 detail
├── /workspaces                     # Workspace list
│   ├── /new                        # US-0501
│   └── /:workspaceId              # Workspace panel
│       ├── /mobs                   # MOB assignment
│       ├── /memory                 # US-0502
│       ├── /validation             # US-0503
│       ├── /observability          # US-0504
│       ├── /studio                 # US-0601 – US-0605 System Studio
│       │   ├── /generate           # Expert Agent chat
│       │   ├── /preview/:id        # Proposal preview
│       │   └── /deploy/:id         # Deploy flow
│       └── /systems                # Deployed systems list
│           └── /:systemId          # System detail + monitoring
├── /guardrails                     # US-0701 – US-0704
├── /dashboard                      # US-0901 – US-0904
├── /costs                          # User cost dashboard
│   ├── /breakdown                  # By agent, model, workspace
│   ├── /trend                      # Daily/monthly trends
│   └── /invocations                # Raw invocation log
├── /logs                           # US-1001 – US-1004
├── /notifications                  # Notification center
└── [Copilot Panel]                 # Slide-out overlay, not a route — available on all pages
```

## 3. Admin Portal

### 3.1 Responsibility

Provide the administrator experience for RBAC management, Skill/knowledge base distribution, resource monitoring, AWS permission management, and security scanning.

### 3.2 Mapped User Stories

| Module | Stories | Key Features |
|--------|---------|-------------|
| RBAC | US-1101 – US-1104 | Role hierarchy, quotas, user management, audit reports |
| Distribution | US-1201 – US-1204 | Skill publishing, KB publishing, compliance review, approval queue |
| Usage Dashboard | US-1301 – US-1304 | Org/dept/user drill-down charts, report export |
| Cost Intelligence | US-1301 – US-1304 | Org cost overview, dept/user drill-down, model breakdown, top consumers, anomalies, budgets, forecasts, report generation |
| AWS Permissions | US-1401 – US-1404 | IAM policy manager, least-privilege recommender, batch ops |
| Security | US-1501 – US-1504 | Scan results, alert triage, private messaging, compliance scores |
| Audit Platform | Cross-cutting | Event search, session reconstruction, investigation workbench, compliance reports, anomaly triage |

### 3.3 Technology Stack

Same as User Portal (shared monorepo with shared component library).

### 3.4 Routing Structure

```
/admin
├── /login
├── /dashboard                      # Org-wide overview
├── /users                          # US-1103 user management
│   └── /:userId                    # User detail, quota adjustment
├── /roles                          # US-1101, US-1102 role/quota management
├── /skills                         # US-1201, US-1204 Skill distribution + approval
├── /knowledge-bases                # US-1202 KB distribution
├── /reviews                        # US-1203 compliance review queue
├── /usage                          # US-1301 – US-1304 usage analytics
│   ├── /departments/:deptId        # Department drill-down
│   └── /users/:userId              # User drill-down
├── /aws-permissions                # US-1401 – US-1404
├── /security                       # US-1501 – US-1504
│   ├── /scans                      # Scan history
│   ├── /alerts                     # Alert triage
│   └── /scores                     # Compliance scores
├── /cost-intelligence              # Cost analytics
│   ├── /overview                   # Org-wide summary
│   ├── /departments/:deptId        # Department drill-down
│   ├── /users/:userId              # User drill-down
│   ├── /models                     # By-model breakdown
│   ├── /systems                    # By-system breakdown
│   ├── /budgets                    # Budget management
│   ├── /anomalies                  # Cost anomalies
│   ├── /forecasts                  # Cost projections
│   └── /reports                    # Report generation/download
├── /messages                       # Private messaging to users
└── /audit                          # Centralized Audit Platform
    ├── /dashboard                  # Event volume, top actors, high-risk events
    ├── /search                     # Full-text + structured event search
    ├── /timeline/users/:userId     # User session reconstruction
    ├── /timeline/agents/:agentId   # Agent activity reconstruction
    ├── /investigate/:entityId      # Pivot-based investigation workbench
    ├── /compliance                 # Compliance dashboard + control coverage
    │   └── /:framework            # SOC2, ISO27001, GDPR detail
    ├── /anomalies                  # Anomaly list + triage
    └── /exports                    # Export history + schedule
```

## 4. Shared Design System

```
packages/
├── design-system/                  # Shared component library
│   ├── tokens/                     # Colors, spacing, typography
│   ├── components/                 # Button, Card, Table, Form, Modal, ...
│   ├── layouts/                    # Shell, Sidebar, Breadcrumb
│   └── themes/                     # Light + Dark theme definitions
├── user-portal/                    # User-facing SPA
└── admin-portal/                   # Admin-facing SPA
```

## 5. Non-Functional Requirements

| Requirement | Target |
|-------------|--------|
| First Contentful Paint | < 1.5s |
| Time to Interactive | < 3s |
| Lighthouse Performance | > 90 |
| Bundle size (gzipped) | < 300KB initial |
| Browser support | Chrome/Edge/Safari/Firefox latest 2 versions |
| Accessibility | WCAG 2.1 AA |
| Responsive breakpoints | 768px (tablet), 1280px (desktop) |
