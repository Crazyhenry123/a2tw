import { useQuery, useMutation } from '@tanstack/react-query';
import { apiClient } from '../client';

export function useDeploymentMetrics(deploymentId: string) {
  return useQuery({
    queryKey: ['metrics', deploymentId],
    queryFn: () => apiClient.get(`/api/v1/metrics/${deploymentId}`).then((r) => r.data),
    enabled: !!deploymentId,
  });
}

export function useHealthScore(deploymentId: string) {
  return useQuery({
    queryKey: ['metrics', deploymentId, 'health-score'],
    queryFn: () => apiClient.get(`/api/v1/metrics/${deploymentId}/health-score`).then((r) => r.data),
    enabled: !!deploymentId,
  });
}

export function useIngestMetric() {
  return useMutation({
    mutationFn: (data: { deployment_id: string; metric_name: string; value: number }) =>
      apiClient.post('/api/v1/metrics/ingest', data).then((r) => r.data),
  });
}
