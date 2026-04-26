import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';
import type { SyncResult, SyncStatus } from './useMCPServers';

export interface AgentSkill {
  id: string;
  name: string;
  display_name: string;
  description: string;
  source: string;
  category: string;
  repository_url: string;
  skill_format: string;
  skill_md_content?: string;
  files?: Array<{ name: string; type: string; size: number; url: string }>;
  stars?: number;
  icon_url?: string;
}

export function useSkillCatalog(params?: { q?: string; category?: string; source?: string; limit?: number }) {
  return useQuery({
    queryKey: ['skill-catalog', params],
    queryFn: () =>
      apiClient.get<{ skills: AgentSkill[]; total: number }>('/api/v1/resources/skills', { params }).then((r) => r.data),
  });
}

export function useSkillDetail(skillId: string | undefined) {
  return useQuery({
    queryKey: ['skill-catalog', 'detail', skillId],
    queryFn: () => apiClient.get<AgentSkill>(`/api/v1/resources/skills/${skillId}`).then((r) => r.data),
    enabled: !!skillId,
  });
}

export function useSkillSyncStatus() {
  return useQuery({
    queryKey: ['skill-catalog', 'sync-status'],
    queryFn: () =>
      apiClient.get<SyncStatus>('/api/v1/resources/skills/sync-status').then((r) => r.data),
    staleTime: 30_000,
  });
}

export function useSyncSkillCatalog() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (args?: { source?: string }) => {
      const params = args?.source ? { source: args.source } : undefined;
      return apiClient
        .post<SyncResult>('/api/v1/resources/skills/sync', null, params ? { params } : undefined)
        .then((r) => r.data);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['skill-catalog'] });
      qc.invalidateQueries({ queryKey: ['skill-catalog', 'sync-status'] });
    },
  });
}
