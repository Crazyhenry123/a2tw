import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface MOB {
  id: string;
  user_id: string;
  name: string;
  description: string;
  target_task: string;
  instructions?: string;
  topology_type: string;
  status: string;
  members: { agent_id: string; role_in_mob: string | null; execution_order: number | null }[];
  mcp_servers: { catalog_id: string; resource_name: string }[];
  created_at: string;
  updated_at: string;
}

interface MOBCreate {
  name: string;
  description?: string;
  target_task: string;
  instructions?: string;
  topology_type: string;
  agent_ids?: string[];
}

export function useMobs(params?: { offset?: number; limit?: number }) {
  return useQuery({
    queryKey: ['mobs', params],
    queryFn: () => apiClient.get<{ items: MOB[]; total: number }>('/api/v1/mobs', { params }).then((r) => r.data),
  });
}

export function useMob(id: string) {
  return useQuery({
    queryKey: ['mobs', id],
    queryFn: () => apiClient.get<MOB>(`/api/v1/mobs/${id}`).then((r) => r.data),
    enabled: !!id,
  });
}

export function useCreateMob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: MOBCreate) => apiClient.post<MOB>('/api/v1/mobs', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['mobs'] }),
  });
}

export function useUpdateMob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...data }: { id: string; name?: string; description?: string; target_task?: string; instructions?: string; topology_type?: string; status?: string }) =>
      apiClient.patch<MOB>(`/api/v1/mobs/${id}`, data).then((r) => r.data),
    onSuccess: (data, vars) => {
      qc.setQueryData(['mobs', vars.id], data);
      qc.invalidateQueries({ queryKey: ['mobs'] });
    },
  });
}

export function useDeleteMob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiClient.delete(`/api/v1/mobs/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['mobs'] }),
  });
}

export function useAddMobMember() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ mobId, ...data }: { mobId: string; agent_id: string; role_in_mob: string; execution_order: number }) =>
      apiClient.post<MOB>(`/api/v1/mobs/${mobId}/members`, data).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['mobs', vars.mobId] }),
  });
}

export function useRemoveMobMember() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ mobId, agentId }: { mobId: string; agentId: string }) =>
      apiClient.delete(`/api/v1/mobs/${mobId}/members/${agentId}`).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['mobs', vars.mobId] }),
  });
}

export function useAddMobMcpServer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ mobId, catalog_id, resource_name }: { mobId: string; catalog_id: string; resource_name: string }) =>
      apiClient.post<MOB>(`/api/v1/mobs/${mobId}/mcp-servers`, { catalog_id, resource_name }).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['mobs', vars.mobId] }),
  });
}

export function useRemoveMobMcpServer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ mobId, catalogId }: { mobId: string; catalogId: string }) =>
      apiClient.delete(`/api/v1/mobs/${mobId}/mcp-servers/${catalogId}`).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['mobs', vars.mobId] }),
  });
}
