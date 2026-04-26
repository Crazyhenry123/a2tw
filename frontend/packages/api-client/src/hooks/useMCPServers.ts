import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export type MCPSourceRegistry =
  | 'official'
  | 'smithery'
  | 'npm'
  | 'pypi'
  | 'mcp_servers_readme'
  | 'awslabs_mcp'
  | 'pulsemcp';

export interface MCPServer {
  id: string;
  name: string;
  display_name: string;
  description: string;
  source_registry: MCPSourceRegistry;
  repository_url: string;
  transport: string;
  endpoint_url: string;
  install_command: string;
  categories: string[];
  tools: Array<{ name: string; description: string; input_schema: Record<string, any> }>;
  tool_count: number;
  stars: number;
  verified: boolean;
  icon_url: string;
  readme?: string;
  version?: string;
  homepage?: string;
  tier?: 1 | 2;
  pinned?: boolean;
  popularity_github_stars?: number;
}

export interface SyncResult {
  synced: number;
  total: number;
  added: number;
  updated: number;
  removed: number;
  sources: string[];
  breakdown: Record<string, number>;
  last_synced_at: string;
  elapsed_ms: number;
}

export interface SyncStatus {
  last_synced_at: string | null;
  total: number;
  tier1_count?: number;
  tier2_count?: number;
  sources: Array<{ source: string; last_synced_at: string | null; count: number }>;
  all_sources: string[];
}

export function useMCPServers(params?: { q?: string; category?: string; source?: string; limit?: number }) {
  return useQuery({
    queryKey: ['mcp-servers', params],
    queryFn: () =>
      apiClient.get<{ servers: MCPServer[]; total: number }>('/api/v1/resources/mcp-servers', { params }).then((r) => r.data),
  });
}

export function useMCPServerDetail(serverId: string | undefined) {
  return useQuery({
    queryKey: ['mcp-servers', 'detail', serverId],
    queryFn: () => apiClient.get<MCPServer>('/api/v1/resources/mcp-servers/detail', { params: { id: serverId } }).then((r) => r.data),
    enabled: !!serverId,
  });
}

export function useMCPSyncStatus() {
  return useQuery({
    queryKey: ['mcp-servers', 'sync-status'],
    queryFn: () =>
      apiClient.get<SyncStatus>('/api/v1/resources/mcp-servers/sync-status').then((r) => r.data),
    staleTime: 30_000,
  });
}

export function useSyncMCPCatalog() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (args?: { limit?: number; source?: string } | number) => {
      const params =
        typeof args === 'number'
          ? { limit: args }
          : { limit: args?.limit ?? 200, ...(args?.source ? { source: args.source } : {}) };
      return apiClient
        .post<SyncResult>('/api/v1/resources/mcp-servers/sync', null, { params })
        .then((r) => r.data);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['mcp-servers'] });
      qc.invalidateQueries({ queryKey: ['mcp-servers', 'sync-status'] });
    },
  });
}

export function useMCPCategories() {
  return useQuery({
    queryKey: ['mcp-servers', 'categories'],
    queryFn: () => apiClient.get<Array<{ name: string; count: number }>>('/api/v1/resources/mcp-servers/categories').then((r) => r.data),
  });
}

/**
 * Fire-and-forget selection recorder.  Increments the promotion ZSET so
 * items picked by 3+ users auto-promote into Tier 1 on the next sync.
 */
export function useRecordMCPSelection() {
  return useMutation({
    mutationFn: (item_id: string) =>
      apiClient
        .post<void>('/api/v1/resources/mcp-servers/selections', { item_id })
        .then(() => undefined),
  });
}
