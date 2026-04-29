import React, { Suspense, lazy } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { Spin } from 'antd';
import { MainLayout } from './MainLayout';
import { AdminLayout } from './AdminLayout';
import { DeptLayout } from './DeptLayout';
import { useAppStore } from './store';

// ── User feature pages ──
const LoginPage = lazy(() => import('../features/auth/LoginPage'));
const ProfilePage = lazy(() => import('../features/profile/ProfilePage'));
const DashboardPage = lazy(() => import('../features/dashboard/DashboardPage'));
const CredentialsPage = lazy(() => import('../features/credentials/CredentialsPage'));
const AssistantsPage = lazy(() => import('../features/assistants/AssistantsPage'));
const AgentCreatePage = lazy(() => import('../features/assistants/AgentCreatePage'));
const AgentDetailPage = lazy(() => import('../features/assistants/AgentDetailPage'));
const TeamsPage = lazy(() => import('../features/teams/TeamsPage'));
const TeamCreatePage = lazy(() => import('../features/teams/TeamCreatePage'));
const TeamDetailPage = lazy(() => import('../features/teams/TeamDetailPage'));
const WorkspacesPage = lazy(() => import('../features/workspaces/WorkspacesPage'));
const WorkspaceCreatePage = lazy(() => import('../features/workspaces/WorkspaceCreatePage'));
const WorkspaceDetailPage = lazy(() => import('../features/workspaces/WorkspaceDetailPage'));
const GuardrailsPage = lazy(() => import('../features/guardrails/GuardrailsPage'));
const GuardrailDetailPage = lazy(() => import('../features/guardrails/GuardrailDetailPage'));
const CostsPage = lazy(() => import('../features/costs/CostsPage'));
const LogsPage = lazy(() => import('../features/logs/LogsPage'));
const NotificationsPage = lazy(() => import('../features/notifications/NotificationsPage'));
const MemoryPage = lazy(() => import('../features/memory/MemoryPage'));
const ResourceCatalogPage = lazy(() => import('../features/resources/ResourceCatalogPage'));
const DataSourcesPage = lazy(() => import('../features/data-sources/DataSourcesPage'));
const ExternalRegistryPage = lazy(() => import('../features/external-registry/ExternalRegistryPage'));
const AutopilotPage = lazy(() => import('../features/autopilot/AutopilotPage'));
const PolicyDashboardPage = lazy(() => import('../features/harness/PolicyDashboardPage'));
const CedarPoliciesPage = lazy(() => import('../features/harness/CedarPoliciesPage'));
const PackageReviewPage = lazy(() => import('../features/packages/PackageReviewPage'));
const PackagesListPage = lazy(() => import('../features/packages/PackagesListPage'));
const ProposalEditorPage = lazy(() => import('../features/proposals/editor/ProposalEditorPage'));
const DeploymentDetailPage = lazy(() => import('../features/deployments/DeploymentDetailPage'));
const MonitoringPage = lazy(() => import('../features/monitoring/MonitoringPage'));

// ── Global Admin pages ──
const AdminDashboardPage = lazy(() => import('../features/admin/AdminDashboardPage'));
const AdminUsersPage = lazy(() => import('../features/admin/UsersPage'));
const AdminRolesPage = lazy(() => import('../features/admin/RolesPage'));
const AdminQuotasPage = lazy(() => import('../features/admin/QuotasPage'));
const AdminApprovalInboxPage = lazy(() => import('../features/admin/ApprovalInboxPage'));
const AdminPackageEscalationsPage = lazy(() => import('../features/admin/PackageEscalationsInboxPage'));
const AdminUsagePage = lazy(() => import('../features/admin/UsagePage'));
const AdminCostPage = lazy(() => import('../features/admin/AdminCostPage'));
const AdminSecurityPage = lazy(() => import('../features/admin/AdminSecurityPage'));
const AdminMemoryQuotasPage = lazy(() => import('../features/admin/MemoryQuotasPage'));
const AdminDepartmentsPage = lazy(() => import('../features/admin/DepartmentsPage'));
const AdminCatalogPage = lazy(() => import('../features/admin/CatalogPage'));

// ── Department Admin pages ──
const DeptDashboardPage = lazy(() => import('../features/dept/DeptDashboardPage'));
const DeptUsersPage = lazy(() => import('../features/dept/DeptUsersPage'));
const DeptResourcesPage = lazy(() => import('../features/dept/DeptResourcesPage'));
const DeptKnowledgeBasesPage = lazy(() => import('../features/dept/DeptKnowledgeBasesPage'));
const DeptSkillsPage = lazy(() => import('../features/dept/DeptSkillsPage'));
const DeptGatewayPage = lazy(() => import('../features/dept/DeptGatewayPage'));
const DeptWorkstationPage = lazy(() => import('../features/dept/DeptWorkstationPage'));

// ── Role-based redirect after login ──
function RoleRedirect() {
  const user = useAppStore((s) => s.user);
  if (!user) return <Navigate to="/login" replace />;
  if (user.role_level === 0) return <Navigate to="/admin/dashboard" replace />;
  if (user.role_level === 1) return <Navigate to="/dept/dashboard" replace />;
  return <Navigate to="/dashboard" replace />;
}

const Loading = () => (
  <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '50vh' }}>
    <Spin size="large" />
  </div>
);

export function AppRoutes() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/" element={<RoleRedirect />} />

        {/* ── User Portal (level 2+) ── */}
        <Route element={<MainLayout />}>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/autopilot" element={<AutopilotPage />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/credentials" element={<CredentialsPage />} />
          <Route path="/personas" element={<AssistantsPage />} />
          <Route path="/personas/new" element={<AgentCreatePage />} />
          <Route path="/personas/:agentId" element={<AgentDetailPage />} />
          <Route path="/teams" element={<TeamsPage />} />
          <Route path="/teams/new" element={<TeamCreatePage />} />
          <Route path="/teams/:mobId" element={<TeamDetailPage />} />
          <Route path="/workspaces" element={<WorkspacesPage />} />
          <Route path="/workspaces/new" element={<WorkspaceCreatePage />} />
          <Route path="/workspaces/:workspaceId" element={<WorkspaceDetailPage />} />
          <Route path="/guardrails" element={<GuardrailsPage />} />
          <Route path="/guardrails/:guardrailId" element={<GuardrailDetailPage />} />
          <Route path="/costs" element={<CostsPage />} />
          <Route path="/logs" element={<LogsPage />} />
          <Route path="/notifications" element={<NotificationsPage />} />
          <Route path="/memory" element={<MemoryPage />} />
          <Route path="/resources" element={<ResourceCatalogPage />} />
          <Route path="/data-sources" element={<DataSourcesPage />} />
          <Route path="/cedar-policies" element={<CedarPoliciesPage />} />
          <Route path="/policy-gate" element={<PolicyDashboardPage />} />
          <Route path="/deployments/:deploymentId" element={<DeploymentDetailPage />} />
          <Route path="/monitoring" element={<MonitoringPage />} />
          <Route path="/monitoring/:deploymentId" element={<MonitoringPage />} />
          <Route path="/workspaces/:wid/packages" element={<PackagesListPage />} />
          <Route path="/workspaces/:wid/packages/:pkgId" element={<PackageReviewPage />} />
          <Route path="/workspaces/:wid/proposals/:pid/package" element={<PackageReviewPage />} />
          <Route
            path="/workspaces/:workspaceId/proposals/:proposalId/edit"
            element={<ProposalEditorPage />}
          />
        </Route>

        {/* ── Department Admin (level 1) — dedicated layout ── */}
        <Route element={<DeptLayout />}>
          <Route path="/dept/dashboard" element={<DeptDashboardPage />} />
          <Route path="/dept/users" element={<DeptUsersPage />} />
          <Route path="/dept/resources" element={<DeptResourcesPage />} />
          <Route path="/dept/knowledge-bases" element={<DeptKnowledgeBasesPage />} />
          <Route path="/dept/skills" element={<DeptSkillsPage />} />
          <Route path="/dept/gateway" element={<DeptGatewayPage />} />
          <Route path="/dept/workstation" element={<DeptWorkstationPage />} />
          <Route path="/dept/cedar-policies" element={<CedarPoliciesPage />} />
          <Route path="/dept/policy-gate" element={<PolicyDashboardPage />} />
          <Route path="/dept/escalations" element={<AdminPackageEscalationsPage />} />
        </Route>

        {/* ── Global Admin (level 0) — dedicated layout ── */}
        <Route element={<AdminLayout />}>
          <Route path="/admin/dashboard" element={<AdminDashboardPage />} />
          <Route path="/admin/departments" element={<AdminDepartmentsPage />} />
          <Route path="/admin/catalog" element={<AdminCatalogPage />} />
          <Route path="/admin/users" element={<AdminUsersPage />} />
          <Route path="/admin/roles" element={<AdminRolesPage />} />
          <Route path="/admin/quotas" element={<AdminQuotasPage />} />
          <Route path="/admin/approvals" element={<AdminApprovalInboxPage />} />
          <Route path="/admin/skills" element={<Navigate to="/admin/approvals" replace />} />
          <Route path="/admin/tools" element={<Navigate to="/admin/approvals" replace />} />
          <Route path="/admin/dept-tool-approvals" element={<Navigate to="/admin/approvals" replace />} />
          <Route path="/admin/escalations" element={<AdminPackageEscalationsPage />} />
          <Route path="/admin/usage" element={<AdminUsagePage />} />
          <Route path="/admin/cost" element={<AdminCostPage />} />
          <Route path="/admin/security" element={<AdminSecurityPage />} />
          <Route path="/admin/memory-quotas" element={<AdminMemoryQuotasPage />} />
          <Route path="/admin/guardrails" element={<GuardrailsPage />} />
          <Route path="/admin/guardrails/:guardrailId" element={<GuardrailDetailPage />} />
          <Route path="/admin/registry" element={<ExternalRegistryPage />} />
          <Route path="/admin/cedar-policies" element={<CedarPoliciesPage />} />
          <Route path="/admin/policy-gate" element={<PolicyDashboardPage />} />
        </Route>
      </Routes>
    </Suspense>
  );
}
