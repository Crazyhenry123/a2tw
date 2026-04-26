import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

// ── Cedar Policies ──

export function useCedarPolicies(params?: { scope_level?: string; status?: string }) {
  return useQuery({
    queryKey: ['cedar-policies', params],
    queryFn: () => apiClient.get('/api/v1/cedar-policies', { params }).then((r) => r.data),
  });
}

export function useCedarPolicy(id: string) {
  return useQuery({
    queryKey: ['cedar-policies', id],
    queryFn: () => apiClient.get(`/api/v1/cedar-policies/${id}`).then((r) => r.data),
    enabled: !!id,
  });
}

export function useCreateCedarPolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { cedar_text: string; scope_level: string; scope_id?: string; guardrail_id?: string }) =>
      apiClient.post('/api/v1/cedar-policies', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['cedar-policies'] }),
  });
}

export function useUpdateCedarPolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...data }: { id: string; cedar_text?: string; status?: string }) =>
      apiClient.patch(`/api/v1/cedar-policies/${id}`, data).then((r) => r.data),
    onSuccess: (_, vars) => {
      qc.invalidateQueries({ queryKey: ['cedar-policies', vars.id] });
      qc.invalidateQueries({ queryKey: ['cedar-policies'] });
    },
  });
}

export function useDeleteCedarPolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiClient.delete(`/api/v1/cedar-policies/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['cedar-policies'] }),
  });
}

export function useActivateCedarPolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiClient.post(`/api/v1/cedar-policies/${id}/activate`).then((r) => r.data),
    onSuccess: (_, id) => {
      qc.invalidateQueries({ queryKey: ['cedar-policies', id] });
      qc.invalidateQueries({ queryKey: ['cedar-policies'] });
    },
  });
}

export function useDeactivateCedarPolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiClient.post(`/api/v1/cedar-policies/${id}/deactivate`).then((r) => r.data),
    onSuccess: (_, id) => {
      qc.invalidateQueries({ queryKey: ['cedar-policies', id] });
      qc.invalidateQueries({ queryKey: ['cedar-policies'] });
    },
  });
}

export function useCompileCedarPolicy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { guardrail_id?: string; agent_id?: string; mob_id?: string; description?: string }) =>
      apiClient.post('/api/v1/cedar-policies/compile', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['cedar-policies'] }),
  });
}

// ── Policy Gate ──

export function usePolicyDecisions(params?: { agent_id?: string; session_id?: string; decision?: string; limit?: number }) {
  return useQuery({
    queryKey: ['policy-decisions', params],
    queryFn: () => apiClient.get('/api/v1/guardrails/policy-gate/decisions', { params }).then((r) => r.data),
  });
}

export function usePolicyDecision(id: string) {
  return useQuery({
    queryKey: ['policy-decisions', id],
    queryFn: () => apiClient.get(`/api/v1/guardrails/policy-gate/decisions/${id}`).then((r) => r.data),
    enabled: !!id,
  });
}

export function useSyncPolicyDecisions() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiClient.post('/api/v1/guardrails/policy-gate/sync').then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['policy-decisions'] }),
  });
}

export function useEvaluateToolCall() {
  return useMutation({
    mutationFn: (data: { agent_id: string; session_id?: string; mob_id?: string; tool_name: string; tool_args?: Record<string, unknown> }) =>
      apiClient.post('/api/v1/guardrails/policy-gate/evaluate', data).then((r) => r.data),
  });
}

// ── MOB Executions ──

export function useExecuteMob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ mobId, task_input }: { mobId: string; task_input: Record<string, unknown> }) =>
      apiClient.post(`/api/v1/mobs/${mobId}/execute`, { task_input }).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['mob-executions', vars.mobId] }),
  });
}

export function useMobExecutions(mobId: string, params?: { offset?: number; limit?: number }) {
  return useQuery({
    queryKey: ['mob-executions', mobId, params],
    queryFn: () => apiClient.get(`/api/v1/mobs/${mobId}/executions`, { params }).then((r) => r.data),
    enabled: !!mobId,
    refetchInterval: 10000, // refresh list every 10s to pick up status changes
  });
}

export function useMobExecution(mobId: string, executionId: string) {
  return useQuery({
    queryKey: ['mob-executions', mobId, executionId],
    queryFn: () => apiClient.get(`/api/v1/mobs/${mobId}/executions/${executionId}`).then((r) => r.data),
    enabled: !!mobId && !!executionId,
    refetchInterval: (query) => {
      const data = query.state.data as any;
      return data?.status === 'running' ? 3000 : false;
    },
  });
}

export function useCancelExecution() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ mobId, executionId }: { mobId: string; executionId: string }) =>
      apiClient.post(`/api/v1/mobs/${mobId}/executions/${executionId}/cancel`).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['mob-executions', vars.mobId] }),
  });
}

// ── Checkpoints ──

export function useCheckpoints(sessionId: string) {
  return useQuery({
    queryKey: ['checkpoints', sessionId],
    queryFn: () => apiClient.get(`/api/v1/sessions/${sessionId}/checkpoints`).then((r) => r.data),
    enabled: !!sessionId,
  });
}

export function useCreateCheckpoint() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ sessionId, is_rollback_point }: { sessionId: string; is_rollback_point?: boolean }) =>
      apiClient.post(`/api/v1/sessions/${sessionId}/checkpoints`, { is_rollback_point }).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['checkpoints', vars.sessionId] }),
  });
}

export function useRollback() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ sessionId, checkpointId }: { sessionId: string; checkpointId: string }) =>
      apiClient.post(`/api/v1/sessions/${sessionId}/rollback/${checkpointId}`).then((r) => r.data),
    onSuccess: (_, vars) => {
      qc.invalidateQueries({ queryKey: ['checkpoints', vars.sessionId] });
      qc.invalidateQueries({ queryKey: ['sessions', vars.sessionId] });
    },
  });
}
