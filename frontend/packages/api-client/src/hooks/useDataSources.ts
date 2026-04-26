import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface DataSource {
  id: string;
  user_id: string;
  name: string;
  description: string;
  instructions?: string;
  source_type: 's3_prefix' | 'dynamodb_table' | 'bedrock_kb' | 'rds_database' | 'opensearch_index';
  source_config: Record<string, any>;
  discovered_resource_arn: string | null;
  region: string;
  status: string;
  mob_ids: string[];
  workspace_ids: string[];
  created_at: string;
  updated_at: string;
}

interface DataSourceList {
  items: DataSource[];
  total: number;
  offset: number;
  limit: number;
}

interface DataSourceCreate {
  name: string;
  description?: string;
  instructions?: string;
  source_type: DataSource['source_type'];
  source_config: Record<string, any>;
  discovered_resource_arn?: string;
  region?: string;
}

interface DataSourceUpdate {
  name?: string;
  description?: string;
  instructions?: string;
  source_config?: Record<string, any>;
  status?: string;
}

export function useDataSources(params?: { source_type?: string; offset?: number; limit?: number }) {
  return useQuery({
    queryKey: ['data-sources', params],
    queryFn: () =>
      apiClient.get<DataSourceList>('/api/v1/data-sources', { params }).then((r) => r.data),
  });
}

export function useDataSource(id: string | undefined) {
  return useQuery({
    queryKey: ['data-sources', id],
    queryFn: () => apiClient.get<DataSource>(`/api/v1/data-sources/${id}`).then((r) => r.data),
    enabled: !!id,
  });
}

export function useCreateDataSource() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: DataSourceCreate) =>
      apiClient.post<DataSource>('/api/v1/data-sources', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['data-sources'] }),
  });
}

export function useUpdateDataSource() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...data }: DataSourceUpdate & { id: string }) =>
      apiClient.patch<DataSource>(`/api/v1/data-sources/${id}`, data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['data-sources'] }),
  });
}

export function useDeleteDataSource() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiClient.delete(`/api/v1/data-sources/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['data-sources'] }),
  });
}

export function useBindDataSourceToMob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ dsId, mobId }: { dsId: string; mobId: string }) =>
      apiClient.post(`/api/v1/data-sources/${dsId}/mobs`, { mob_id: mobId }).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['data-sources'] });
      qc.invalidateQueries({ queryKey: ['mobs'] });
    },
  });
}

export function useUnbindDataSourceFromMob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ dsId, mobId }: { dsId: string; mobId: string }) =>
      apiClient.delete(`/api/v1/data-sources/${dsId}/mobs/${mobId}`).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['data-sources'] });
      qc.invalidateQueries({ queryKey: ['mobs'] });
    },
  });
}

export function useBindDataSourceToWorkspace() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ dsId, workspaceId }: { dsId: string; workspaceId: string }) =>
      apiClient.post(`/api/v1/data-sources/${dsId}/workspaces`, { workspace_id: workspaceId }).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['data-sources'] });
      qc.invalidateQueries({ queryKey: ['workspaces'] });
    },
  });
}

export function useUnbindDataSourceFromWorkspace() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ dsId, workspaceId }: { dsId: string; workspaceId: string }) =>
      apiClient.delete(`/api/v1/data-sources/${dsId}/workspaces/${workspaceId}`).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['data-sources'] });
      qc.invalidateQueries({ queryKey: ['workspaces'] });
    },
  });
}
