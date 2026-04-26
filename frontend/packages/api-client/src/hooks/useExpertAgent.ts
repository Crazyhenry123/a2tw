import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface ExpertAgentConfig {
  workspace_id: string;
  model_id: string;
  system_prompt: string | null;
  temperature: number;
  max_tokens: number;
}

export function useExpertAgentConfig(workspaceId: string) {
  return useQuery({
    queryKey: ['expert-agent', workspaceId],
    queryFn: () =>
      apiClient.get<ExpertAgentConfig>(`/api/v1/workspaces/${workspaceId}/expert-agent`).then((r) => r.data),
    enabled: !!workspaceId,
    retry: false, // May not exist yet
  });
}

export function useSaveExpertAgentConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ workspaceId, ...data }: { workspaceId: string } & Partial<ExpertAgentConfig>) =>
      apiClient.put(`/api/v1/workspaces/${workspaceId}/expert-agent`, data).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['expert-agent', vars.workspaceId] }),
  });
}
