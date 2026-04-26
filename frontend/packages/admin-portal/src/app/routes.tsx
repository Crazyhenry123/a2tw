import React, { Suspense, lazy } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { Spin } from 'antd';
import { AdminLayout } from './AdminLayout';
import { useAdminStore } from './store';

// Lazy-loaded admin pages
const AdminLoginPage = lazy(() => import('../features/auth/AdminLoginPage'));
const DashboardPage = lazy(() => import('../features/dashboard/DashboardPage'));
const UsersPage = lazy(() => import('../features/users/UsersPage'));
const RolesPage = lazy(() => import('../features/roles/RolesPage'));
const QuotasPage = lazy(() => import('../features/quotas/QuotasPage'));
const SkillsPage = lazy(() => import('../features/skills/SkillsPage'));
const SecurityPage = lazy(() => import('../features/security/SecurityPage'));
const UsagePage = lazy(() => import('../features/usage/UsagePage'));
const CostPage = lazy(() => import('../features/cost/CostPage'));
const MemoryQuotasPage = lazy(() => import('../features/memory-quotas/MemoryQuotasPage'));

function RequireAdmin({ children }: { children: React.ReactNode }) {
  const user = useAdminStore((s) => s.user);
  if (!user) return <Navigate to="/admin/login" replace />;
  if (user.role_level > 1) return <Navigate to="/admin/login" replace />;
  return <>{children}</>;
}

const Loading = () => (
  <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '50vh' }}>
    <Spin size="large" />
  </div>
);

export function AdminRoutes() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/admin/login" element={<AdminLoginPage />} />
        <Route
          element={
            <RequireAdmin>
              <AdminLayout />
            </RequireAdmin>
          }
        >
          <Route path="/" element={<Navigate to="/admin/dashboard" replace />} />
          <Route path="/admin/dashboard" element={<DashboardPage />} />
          <Route path="/admin/users" element={<UsersPage />} />
          <Route path="/admin/roles" element={<RolesPage />} />
          <Route path="/admin/quotas" element={<QuotasPage />} />
          <Route path="/admin/skills" element={<SkillsPage />} />
          <Route path="/admin/security" element={<SecurityPage />} />
          <Route path="/admin/usage" element={<UsagePage />} />
          <Route path="/admin/cost" element={<CostPage />} />
          <Route path="/admin/memory-quotas" element={<MemoryQuotasPage />} />
        </Route>
      </Routes>
    </Suspense>
  );
}
