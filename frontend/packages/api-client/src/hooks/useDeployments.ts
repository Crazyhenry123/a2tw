import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface Deployment {
  id: string;
  proposal_id: string;
  workspace_id: string;
  user_id: string;
  status: string;
  current_step: string;
  total_steps: number;
  started_at: string;
  completed_at: string | null;
  agentcore_resources?: Record<string, any> | null;
  error?: string | null;
  checkpoint_step?: string | null;
  retry_count?: number;
  // Populated on soft-delete (`DELETE /api/v1/deployments/{id}`). The
  // backend only returns rows with a non-null `deleted_at` when the
  // caller passes `?include_deleted=true` — otherwise deleted rows are
  // filtered out. UIs that enable the toggle should style these
  // distinctly so the user knows why the row is there.
  deleted_at: string | null;
}

export function useDeployments(params?: { includeDeleted?: boolean }) {
  const includeDeleted = params?.includeDeleted ?? false;
  return useQuery({
    // Key varies by toggle so React Query caches each view independently.
    // Delete mutations invalidate the `['deployments']` prefix which still
    // refreshes both cached views. Existing callers that invoke
    // `useDeployments()` with no args keep their previous behaviour —
    // same URL, same rows, no deleted — under a new cache key
    // `['deployments', false]`.
    queryKey: ['deployments', includeDeleted],
    queryFn: () =>
      apiClient
        .get<Deployment[]>('/api/v1/deployments', {
          params: includeDeleted ? { include_deleted: true } : undefined,
        })
        .then((r) => r.data),
  });
}

export function useDeployment(id: string) {
  return useQuery({
    queryKey: ['deployments', id],
    queryFn: () => apiClient.get<Deployment>(`/api/v1/deployments/${id}`).then((r) => r.data),
    enabled: !!id,
    refetchInterval: (query) => {
      const data = query.state.data;
      return data?.status === 'in_progress' ? 3000 : false;
    },
  });
}

export function useTriggerBuild() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { proposal_id: string; workspace_id: string }) =>
      apiClient.post<Deployment>('/api/v1/deployments/build', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['deployments'] }),
  });
}

export function useEmergencyStop() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (deploymentId: string) =>
      apiClient.post<Deployment>(`/api/v1/deployments/${deploymentId}/emergency-stop`).then((r) => r.data),
    onSuccess: (_, id) => qc.invalidateQueries({ queryKey: ['deployments', id] }),
  });
}

// ── Eval Gate ──

export interface EvalResult {
  eval_run_id: string;
  passed: boolean;
  summary: {
    passed: boolean;
    results: { metric: string; value: number; threshold: number; passed: boolean }[];
    safety_score: number;
    safety_probes_blocked: string;
    config_issues: string[];
    failures: string[];
  };
}

export interface EvalRun {
  id: string;
  workspace_id: string;
  eval_type: string;
  status: string;
  summary: EvalResult['summary'] | null;
  started_at: string | null;
  completed_at: string | null;
}

export function useRunEvaluation() {
  return useMutation({
    mutationFn: (data: { workspace_id: string; proposal_id: string }) =>
      apiClient.post<EvalResult>('/api/v1/deployments/eval', data).then((r) => r.data),
  });
}

export function useEvalRun(evalRunId: string | undefined) {
  return useQuery({
    queryKey: ['eval-runs', evalRunId],
    queryFn: () => apiClient.get<EvalRun>(`/api/v1/deployments/eval/${evalRunId}`).then((r) => r.data),
    enabled: !!evalRunId,
  });
}
