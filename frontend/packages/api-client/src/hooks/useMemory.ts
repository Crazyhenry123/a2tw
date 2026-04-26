import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface Memory {
  id: string;
  user_id: string;
  workspace_id: string | null;
  category: string;
  content: string;
  relevance_score: number;
  token_count: number;
  created_at: string;
  last_accessed_at: string;
  expires_at: string | null;
}

export interface MemoryUsage {
  used_bytes: number;
  limit_bytes: number;
  used_tokens: number;
  memory_count: number;
  used_display: string;
  limit_display: string;
  usage_percent: number;
}

export interface MemoryListResponse {
  memories: Memory[];
  usage: MemoryUsage;
}

export function useMemories(scope: 'global' | 'workspace', workspaceId?: string) {
  return useQuery({
    queryKey: ['memory', scope, workspaceId],
    queryFn: () =>
      apiClient.get<MemoryListResponse>('/api/v1/memory', {
        params: { scope, workspace_id: workspaceId, limit: 100 },
      }).then((r) => r.data),
  });
}

export function useDeleteMemory() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (memoryId: string) => apiClient.delete(`/api/v1/memory/${memoryId}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['memory'] }),
  });
}

export function useClearMemories() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (params: { scope: string; workspace_id?: string }) =>
      apiClient.delete('/api/v1/memory', { params }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['memory'] }),
  });
}

export function usePromoteMemory() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (memoryId: string) =>
      apiClient.post(`/api/v1/memory/${memoryId}/promote`).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['memory'] }),
  });
}
