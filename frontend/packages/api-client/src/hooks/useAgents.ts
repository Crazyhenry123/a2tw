import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface Agent {
  id: string;
  user_id: string;
  name: string;
  description: string;
  role_type: string;
  model_id: string;
  system_prompt: string;
  status: string;
  created_at: string;
  updated_at: string;
  skills: { skill_id: string; name: string }[];
  tools: { tool_id: string; name: string }[];
  harness: Record<string, any> | null;
}

export interface AgentTemplate {
  id: string;
  name: string;
  role_type: string;
  default_model: string;
  recommended_skills: string[];
  default_output_format: string;
  default_system_prompt: string;
  default_harness: Record<string, any>;
}

interface AgentCreate {
  name: string;
  description?: string;
  role_type: string;
  model_id: string;
  system_prompt?: string;
  skill_ids?: string[];
}

export function useAgents(params?: { status?: string; offset?: number; limit?: number }) {
  return useQuery({
    queryKey: ['agents', params],
    queryFn: () =>
      apiClient.get<{ items: Agent[]; total: number }>('/api/v1/agents', { params }).then((r) => r.data),
  });
}

export function useAgent(id: string) {
  return useQuery({
    queryKey: ['agents', id],
    queryFn: () => apiClient.get<Agent>(`/api/v1/agents/${id}`).then((r) => r.data),
    enabled: !!id,
  });
}

export function useAgentTemplates() {
  return useQuery({
    queryKey: ['agent-templates'],
    queryFn: () =>
      apiClient.get<{ templates: AgentTemplate[] }>('/api/v1/agents/templates').then((r) => r.data),
  });
}

export function useCreateAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: AgentCreate) =>
      apiClient.post<Agent>('/api/v1/agents', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['agents'] }),
  });
}

export function useCreateAgentFromTemplate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { template_id: string; name: string; customizations?: Record<string, any> }) =>
      apiClient.post<Agent>('/api/v1/agents/from-template', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['agents'] }),
  });
}

export function useUpdateAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...data }: { id: string; name?: string; description?: string; model_id?: string; system_prompt?: string; status?: string }) =>
      apiClient.patch<Agent>(`/api/v1/agents/${id}`, data).then((r) => r.data),
    onSuccess: (data, vars) => {
      qc.setQueryData(['agents', vars.id], data);
      qc.invalidateQueries({ queryKey: ['agents'] });
    },
  });
}

export function useDeleteAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiClient.delete(`/api/v1/agents/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['agents'] }),
  });
}

export function useBindSkills() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ agentId, skillIds }: { agentId: string; skillIds: string[] }) =>
      apiClient.put<Agent>(`/api/v1/agents/${agentId}/skills`, { skill_ids: skillIds }).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['agents', vars.agentId] }),
  });
}

export function useUpdateHarness() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ agentId, harness }: { agentId: string; harness: Record<string, any> }) =>
      apiClient.put<Agent>(`/api/v1/agents/${agentId}/harness`, harness).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['agents', vars.agentId] }),
  });
}
