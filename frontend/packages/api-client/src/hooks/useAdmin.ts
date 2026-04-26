import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

/* ---- Typed interfaces ---- */

export interface AdminUser {
  id: string;
  email: string;
  display_name: string;
  department: string;
  department_id: string | null;
  job_title: string;
  status: string;
  role_name: string;
  role_level: number;
  quota_overrides: Record<string, number | null> | null;
  quota_usage: Record<string, number>;
  created_at: string;
  updated_at: string;
}

export interface Role {
  id: string;
  name: string;
  level: number;
  permissions: string[];
  quota_template_id: string | null;
  is_system: boolean;
  created_at: string;
  updated_at: string;
}

export interface QuotaTemplate {
  id: string;
  name: string;
  max_workspaces: number;
  max_mobs_per_workspace: number;
  max_agents: number;
  max_deployed_systems: number;
  monthly_token_limit: number;
  storage_limit_bytes: number;
  created_at: string;
  updated_at: string;
}

// Admin User Management
export function useAdminUsers(params?: { offset?: number; limit?: number; department?: string; search?: string; status?: string; role?: string; include_test?: boolean }) {
  return useQuery({
    queryKey: ['admin', 'users', params],
    queryFn: () => apiClient.get<{ items: AdminUser[]; total: number }>('/api/v1/admin/users', { params }).then((r) => r.data),
  });
}

export function useAssignRole() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, roleId }: { userId: string; roleId: string }) =>
      apiClient.patch(`/api/v1/admin/users/${userId}/role`, { role_id: roleId }).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin', 'users'] }),
  });
}

// Admin Role Management
export function useAdminRoles() {
  return useQuery({
    queryKey: ['admin', 'roles'],
    queryFn: () => apiClient.get<Role[]>('/api/v1/admin/roles').then((r) => r.data),
  });
}

export function useCreateRole() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { name: string; level: number; permissions: string[] }) =>
      apiClient.post<Role>('/api/v1/admin/roles', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin', 'roles'] }),
  });
}

// Admin Quota Management
export function useAdminQuotas() {
  return useQuery({
    queryKey: ['admin', 'quotas'],
    queryFn: () => apiClient.get<QuotaTemplate[]>('/api/v1/admin/quotas').then((r) => r.data),
  });
}

export function useCreateQuota() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: Record<string, any>) =>
      apiClient.post('/api/v1/admin/quotas', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin', 'quotas'] }),
  });
}

// Audit & Usage
export function useAuditEvents() {
  return useQuery({
    queryKey: ['admin', 'audit'],
    queryFn: () => apiClient.get('/api/v1/audit/events').then((r) => r.data),
  });
}

export function useUsageAnalytics() {
  return useQuery({
    queryKey: ['admin', 'usage'],
    queryFn: () => apiClient.get('/api/v1/usage/analytics').then((r) => r.data),
  });
}
