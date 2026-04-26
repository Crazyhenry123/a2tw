import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface Guardrail {
  id: string;
  owner_id: string;
  scope_type: string;
  name: string;
  description: string;
  is_mandatory: boolean;
  rules: Record<string, any>;
  // Structured Bedrock policy configs
  content_filters: Array<{ type: string; input_strength: string; output_strength: string }> | null;
  denied_topics: Array<{ name: string; definition: string; examples: string[] }> | null;
  word_filters: { managed_word_lists: string[]; custom_words: string[] } | null;
  sensitive_info_filters: { pii_entities: Array<{ type: string; action: string }>; regex_patterns: any[] } | null;
  contextual_grounding: { grounding_threshold: number; relevance_threshold: number } | null;
  // Bedrock sync
  bedrock_guardrail_id: string | null;
  bedrock_version: string | null;
  sync_status: string | null;
  last_synced_at: string | null;
  created_at: string;
  updated_at: string;
}

export function useGuardrails() {
  return useQuery({
    queryKey: ['guardrails'],
    queryFn: () => apiClient.get<Guardrail[]>('/api/v1/guardrails').then((r) => r.data),
  });
}

export function useGuardrail(id: string) {
  return useQuery({
    queryKey: ['guardrails', id],
    queryFn: () => apiClient.get<Guardrail>(`/api/v1/guardrails/${id}`).then((r) => r.data),
    enabled: !!id,
  });
}

export function useCreateGuardrail() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { name: string; scope_type: string; rules: Record<string, any>; is_mandatory?: boolean }) =>
      apiClient.post<Guardrail>('/api/v1/guardrails', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['guardrails'] }),
  });
}

export function useUpdateGuardrail() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...data }: { id: string } & Partial<Guardrail>) =>
      apiClient.patch<Guardrail>(`/api/v1/guardrails/${id}`, data).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['guardrails', vars.id] }),
  });
}

export function useDeleteGuardrail() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiClient.delete(`/api/v1/guardrails/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['guardrails'] }),
  });
}

export function useEvaluateContent() {
  return useMutation({
    mutationFn: (data: { content: string; scope_type: string }) =>
      apiClient.post<{ safe: boolean; violations: any[]; processed_content: string }>('/api/v1/guardrails/evaluate', data).then((r) => r.data),
  });
}

export function useScanPrompt() {
  return useMutation({
    mutationFn: (data: { prompt: string }) =>
      apiClient.post<{ safe: boolean; findings: any[]; risk_score: number }>('/api/v1/guardrails/scan-prompt', data).then((r) => r.data),
  });
}

// ── Violations & Mandatory ──

export interface GuardrailViolation {
  id: string;
  guardrail_id: string;
  agent_id: string | null;
  scope_type: string;
  violation_detail: Record<string, any>;
  occurred_at: string;
}

export function useGuardrailViolations(params?: { guardrail_id?: string; agent_id?: string; limit?: number }) {
  return useQuery({
    queryKey: ['guardrail-violations', params],
    queryFn: () =>
      apiClient.get<GuardrailViolation[]>('/api/v1/guardrails-meta/violations', { params }).then((r) => r.data),
  });
}

export function useMandatoryGuardrails() {
  return useQuery({
    queryKey: ['guardrails', 'mandatory'],
    queryFn: () => apiClient.get<Guardrail[]>('/api/v1/guardrails-meta/mandatory').then((r) => r.data),
  });
}

export function useSyncToBedrock() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (guardrailId: string) =>
      apiClient.post<Guardrail>(`/api/v1/guardrails-meta/sync/${guardrailId}`).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['guardrails'] }),
  });
}
