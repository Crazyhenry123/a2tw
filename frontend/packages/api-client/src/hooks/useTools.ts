import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface ToolItem {
  id: string;
  name: string;
  description: string;
  category: string;
  tool_type: string;
  source: string;
  owner_id: string | null;
  status: string;
  endpoint_config: Record<string, any> | null;
  current_version_id: string | null;
  created_at: string | null;
  updated_at: string | null;
}

// Scoped cache keys:
//   ['tools', 'list', params]        → paginated listing
//   ['tools', 'detail', id]          → single tool
//   ['tools', 'marketplace', params] → unified marketplace
// Mutations invalidate only the scope(s) they affect, so a tool edit doesn't
// refetch unrelated caches.

// List user's tools
export function useTools(params?: { status?: string; offset?: number; limit?: number }) {
  return useQuery({
    queryKey: ['tools', 'list', params],
    queryFn: () => apiClient.get<{ items: ToolItem[]; total: number }>('/api/v1/tools', { params }).then((r) => r.data),
  });
}

// Get single tool
export function useTool(id: string) {
  return useQuery({
    queryKey: ['tools', 'detail', id],
    queryFn: () => apiClient.get<ToolItem>(`/api/v1/tools/${id}`).then((r) => r.data),
    enabled: !!id,
  });
}

// Tool marketplace
export function useToolMarketplace(params?: { category?: string; role_type?: string; source?: string; query?: string; offset?: number; limit?: number }) {
  return useQuery({
    queryKey: ['tools', 'marketplace', params],
    queryFn: () =>
      apiClient.get<{ items: ToolItem[]; total: number }>('/api/v1/tools/marketplace', { params }).then((r) => r.data),
  });
}

// Create tool
export function useCreateTool() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { name: string; description?: string; category?: string; tool_type?: string; definition?: Record<string, any>; input_schema?: Record<string, any>; output_schema?: Record<string, any>; endpoint_config?: Record<string, any> }) =>
      apiClient.post<ToolItem>('/api/v1/tools', data).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['tools', 'list'] });
      qc.invalidateQueries({ queryKey: ['tools', 'marketplace'] });
    },
  });
}

// Update tool
export function useUpdateTool() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...data }: { id: string; name?: string; description?: string; category?: string; definition?: Record<string, any>; endpoint_config?: Record<string, any> }) =>
      apiClient.patch<ToolItem>(`/api/v1/tools/${id}`, data).then((r) => r.data),
    onSuccess: (data, vars) => {
      qc.setQueryData(['tools', 'detail', vars.id], data);
      qc.invalidateQueries({ queryKey: ['tools', 'list'] });
      qc.invalidateQueries({ queryKey: ['tools', 'marketplace'] });
    },
  });
}

// Delete tool
export function useDeleteTool() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiClient.delete(`/api/v1/tools/${id}`),
    onSuccess: (_, id) => {
      qc.removeQueries({ queryKey: ['tools', 'detail', id] });
      qc.invalidateQueries({ queryKey: ['tools', 'list'] });
      qc.invalidateQueries({ queryKey: ['tools', 'marketplace'] });
    },
  });
}

// Bind tools to agent (mirrors useBindSkills)
export function useBindTools() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ agentId, toolIds }: { agentId: string; toolIds: string[] }) =>
      apiClient.put(`/api/v1/agents/${agentId}/tools`, { tool_ids: toolIds }).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['agents', vars.agentId] }),
  });
}
