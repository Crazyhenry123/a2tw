import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface Workspace {
  id: string;
  user_id: string;
  name: string;
  description: string;
  business_scenario: string;
  status: string;
  mob_ids: string[];
  credential_names: string[];
  knowledge_base_ids: string[];
  data_source_ids: string[];
  created_at: string;
  updated_at: string;
}

export interface ReadinessResult {
  score: number;
  checks: Record<string, boolean>;
  ready: boolean;
  missing: string[];
}

export function useWorkspaces(params?: { offset?: number; limit?: number }) {
  return useQuery({
    queryKey: ['workspaces', params],
    queryFn: () =>
      apiClient.get<{ items: Workspace[]; total: number }>('/api/v1/workspaces', { params }).then((r) => r.data),
  });
}

export function useWorkspace(id: string) {
  return useQuery({
    queryKey: ['workspaces', id],
    queryFn: () => apiClient.get<Workspace>(`/api/v1/workspaces/${id}`).then((r) => r.data),
    enabled: !!id,
  });
}

export function useWorkspaceReadiness(id: string) {
  return useQuery({
    queryKey: ['workspaces', id, 'readiness'],
    queryFn: () => apiClient.get<ReadinessResult>(`/api/v1/workspaces/${id}/readiness`).then((r) => r.data),
    enabled: !!id,
  });
}

export function useCreateWorkspace() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { name: string; description?: string; business_scenario?: string }) =>
      apiClient.post<Workspace>('/api/v1/workspaces', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['workspaces'] }),
  });
}

export function useUpdateWorkspace() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...data }: { id: string; name?: string; description?: string; business_scenario?: string; status?: string }) =>
      apiClient.patch<Workspace>(`/api/v1/workspaces/${id}`, data).then((r) => r.data),
    onSuccess: (data, vars) => {
      qc.setQueryData(['workspaces', vars.id], data);
      qc.invalidateQueries({ queryKey: ['workspaces'] });
    },
  });
}

export function useDeleteWorkspace() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiClient.delete(`/api/v1/workspaces/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['workspaces'] }),
  });
}

export function useAssignMob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ wsId, mobId }: { wsId: string; mobId: string }) =>
      apiClient.post(`/api/v1/workspaces/${wsId}/mobs`, { mob_id: mobId }).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['workspaces', vars.wsId] }),
  });
}

export function useRemoveMob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ wsId, mobId }: { wsId: string; mobId: string }) =>
      apiClient.delete(`/api/v1/workspaces/${wsId}/mobs/${mobId}`).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['workspaces', vars.wsId] }),
  });
}

export function useAssignKnowledgeBase() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ wsId, kbId }: { wsId: string; kbId: string }) =>
      apiClient.post(`/api/v1/workspaces/${wsId}/knowledge-bases`, { knowledge_base_id: kbId }).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['workspaces', vars.wsId] }),
  });
}

export function useRemoveKnowledgeBase() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ wsId, kbId }: { wsId: string; kbId: string }) =>
      apiClient.delete(`/api/v1/workspaces/${wsId}/knowledge-bases/${kbId}`).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['workspaces', vars.wsId] }),
  });
}
