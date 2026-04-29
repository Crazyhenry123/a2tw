import { useQuery } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface MonitoringDeployment {
  id: string;
  workspace_id: string;
  user_id: string;
  status: string;
  runtime_id: string | null;
  endpoint_id: string | null;
  has_runtime: boolean;
  workspace_name?: string | null;
  proposal_id?: string | null;
  system_type?: string | null;
  started_at?: string | null;
}

export interface MetricSeries {
  values: number[];
  timestamps: string[];
  latest: number;
  total: number;
}

export interface GatewayMetric {
  avg: number;
  max: number;
  p50: number;
  p90: number;
  p99: number;
}

export interface HealthScore {
  score: number;
  status: 'healthy' | 'degraded' | 'critical' | 'unknown';
  components?: {
    latency?: number;
    error_rate?: number;
    availability?: number;
  };
  invocations?: number;
  errors?: number;
  avg_latency_ms?: number;
}

export interface RuntimeMetrics {
  deployment_id: string;
  runtime_id: string | null;
  period_minutes: number;
  collected_at: string | null;
  runtime: {
    invocations?: MetricSeries;
    throttles?: MetricSeries;
    systemerrors?: MetricSeries;
    usererrors?: MetricSeries;
    errors?: MetricSeries;
    latency?: MetricSeries;
    duration?: MetricSeries;
    sessions?: MetricSeries;
  };
  gateway: {
    latency?: GatewayMetric;
    duration?: GatewayMetric;
  };
  health_score: HealthScore;
  available: boolean;
  reason: string | null;
  ever_invoked: boolean;
}

export interface LogEvent {
  timestamp: string;
  ingested_at: string;
  message: string;
  stream: string;
  event_id: string | null;
}

export interface RuntimeLogs {
  deployment_id: string;
  runtime_id: string | null;
  events: LogEvent[];
  next_token: string | null;
  available: boolean;
  reason: string | null;
}

export interface RuntimeStatus {
  deployment_id: string;
  runtime_id: string | null;
  status: string;
  endpoint_status: string | null;
  last_updated_at: string | null;
  failure_reason: string | null;
  runtime_arn: string | null;
  endpoint_arn: string | null;
  runtime_version: string | null;
}

export interface SessionEntry {
  session_id: string;
  first_event_at: string | null;
  last_event_at: string | null;
  stored_bytes: number;
}

export interface RuntimeSessions {
  deployment_id: string;
  runtime_id: string | null;
  sessions: SessionEntry[];
  available: boolean;
  reason: string | null;
}

export function useMonitoringDeployments(limit = 100) {
  return useQuery<MonitoringDeployment[]>({
    queryKey: ['monitoring', 'deployments', limit],
    queryFn: () =>
      apiClient
        .get(`/api/v1/monitoring/deployments`, { params: { limit } })
        .then((r) => r.data),
  });
}

export function useRuntimeMetrics(
  deploymentId: string | undefined,
  periodMinutes: number,
  opts?: { refetchInterval?: number | false },
) {
  return useQuery<RuntimeMetrics>({
    queryKey: ['monitoring', 'metrics', deploymentId, periodMinutes],
    queryFn: () =>
      apiClient
        .get(`/api/v1/monitoring/${deploymentId}/metrics`, {
          params: { period_minutes: periodMinutes },
        })
        .then((r) => r.data),
    enabled: !!deploymentId,
    refetchInterval: opts?.refetchInterval ?? 30_000,
  });
}

// Primitives only, not an args object. Callers that rebuild the args
// object on every render (e.g. `{ filterPattern: state.filter }` inline)
// would change the queryKey identity every keystroke and refetch.
export function useRuntimeLogs(
  deploymentId: string | undefined,
  sinceMinutes: number = 60,
  limit: number = 100,
  filterPattern?: string,
  nextToken?: string,
  refetchInterval: number | false = false,
) {
  return useQuery<RuntimeLogs>({
    queryKey: [
      'monitoring',
      'logs',
      deploymentId,
      sinceMinutes,
      limit,
      filterPattern ?? null,
      nextToken ?? null,
    ],
    queryFn: () =>
      apiClient
        .get(`/api/v1/monitoring/${deploymentId}/logs`, {
          params: {
            since_minutes: sinceMinutes,
            limit,
            ...(filterPattern ? { filter_pattern: filterPattern } : {}),
            ...(nextToken ? { next_token: nextToken } : {}),
          },
        })
        .then((r) => r.data),
    enabled: !!deploymentId,
    refetchInterval,
  });
}

export function useRuntimeStatus(
  deploymentId: string | undefined,
  opts?: { refetchInterval?: number | false },
) {
  return useQuery<RuntimeStatus>({
    queryKey: ['monitoring', 'status', deploymentId],
    queryFn: () =>
      apiClient
        .get(`/api/v1/monitoring/${deploymentId}/runtime-status`)
        .then((r) => r.data),
    enabled: !!deploymentId,
    refetchInterval: opts?.refetchInterval ?? 15_000,
  });
}

export function useRuntimeSessions(
  deploymentId: string | undefined,
  limit = 50,
) {
  return useQuery<RuntimeSessions>({
    queryKey: ['monitoring', 'sessions', deploymentId, limit],
    queryFn: () =>
      apiClient
        .get(`/api/v1/monitoring/${deploymentId}/sessions`, {
          params: { limit },
        })
        .then((r) => r.data),
    enabled: !!deploymentId,
  });
}
