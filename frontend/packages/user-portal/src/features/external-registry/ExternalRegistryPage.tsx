import React, { useState, useMemo, useEffect } from 'react';
import {
  Alert, Badge, Button, Card, Checkbox, Col, Descriptions, Drawer, Empty, Input, Row,
  Segmented, Space, Spin, Table, Tabs, Tag, Tooltip, Typography, message,
} from 'antd';
import {
  ApiOutlined, BookOutlined, CloudSyncOutlined, SearchOutlined, StarOutlined,
  CheckCircleOutlined, PlusOutlined, LinkOutlined, CodeOutlined,
  ToolOutlined, FileMarkdownOutlined, FolderOutlined, AppstoreOutlined,
  ClockCircleOutlined,
} from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import {
  useMCPServers, useMCPServerDetail, useSyncMCPCatalog, useMCPSyncStatus,
  useSkillCatalog, useSkillDetail, useSyncSkillCatalog, useSkillSyncStatus,
  useToolMarketplace,
  useCatalogSearchStream,
  useRecordMCPSelection,
  apiClient,
  type MCPServer,
  type AgentSkill,
  type ToolItem,
  type SyncResult,
} from '@a2tw/api-client';
import { useQueryClient } from '@tanstack/react-query';
import { useAppStore } from '../../app/store';
import Markdown from 'react-markdown';

const { Text, Paragraph } = Typography;

// ── Unified item type ────────────────────────────────────────────

type ItemType = 'all' | 'mcp_server' | 'skill' | 'tool';

interface RegistryItem {
  kind: 'mcp_server' | 'skill' | 'tool';
  id: string;
  name: string;
  display_name: string;
  description: string;
  source: string;
  category: string;
  repository_url: string;
  stars: number;
  verified: boolean;
  icon_url: string;
  tier?: 1 | 2;
  pinned?: boolean;
  // MCP-specific
  transport?: string;
  endpoint_url?: string;
  install_command?: string;
  tool_count?: number;
  // Skill-specific
  skill_format?: string;
  // Tool-specific
  tool_type?: string;
  endpoint_config?: Record<string, any> | null;
}

// ── Source colors ────────────────────────────────────────────────

const SOURCE_COLORS: Record<string, string> = {
  official: '#1677ff',
  smithery: '#722ed1',
  npm: '#cb3837',
  pypi: '#3775a9',
  'anthropic/skills': '#d4380d',
  anthropic: '#d4380d',
  composio: '#7c3aed',
};

const CAT_COLORS: Record<string, string> = {
  document: '#1677ff', creative: '#722ed1', development: '#52c41a',
  communication: '#fa8c16', brand: '#eb2f96', general: '#8c8c8c',
  data: '#13c2c2', devops: '#2f54eb', search: '#faad14',
  security: '#f5222d', project_management: '#597ef7', sales: '#9254de',
  finance: '#389e0d',
};

function sourceColor(source: string): string {
  const key = source.toLowerCase();
  for (const [k, v] of Object.entries(SOURCE_COLORS)) {
    if (key.includes(k)) return v;
  }
  return '#8c8c8c';
}

function sourceLabel(source: string): string {
  if (source.startsWith('github:')) return source.replace('github:', 'github/');
  return source;
}

// ── Normalize both types into RegistryItem ──────────────────────

// ── Tier badge ─────────────────────────────────────────────────────

function TierBadge({ tier, pinned }: { tier?: 1 | 2; pinned?: boolean }) {
  if (pinned) {
    return <Tag color="gold" style={{ fontSize: 10, margin: 0 }}>Pinned</Tag>;
  }
  if (tier === 2) {
    return <Tag style={{ fontSize: 10, margin: 0 }} bordered>On-demand</Tag>;
  }
  if (tier === 1) {
    return <Tag color="geekblue" style={{ fontSize: 10, margin: 0 }}>Popular</Tag>;
  }
  return null;
}

function mcpToItem(s: MCPServer): RegistryItem {
  return {
    kind: 'mcp_server',
    id: s.id,
    name: s.name,
    display_name: s.display_name || s.name,
    description: s.description || '',
    source: s.source_registry,
    category: s.categories?.[0] || '',
    repository_url: s.repository_url || '',
    stars: s.stars || 0,
    verified: s.verified || false,
    icon_url: s.icon_url || '',
    transport: s.transport,
    endpoint_url: s.endpoint_url,
    install_command: s.install_command,
    tool_count: s.tool_count,
    tier: s.tier,
    pinned: s.pinned,
  };
}

function skillToItem(s: AgentSkill & { tier?: 1 | 2; pinned?: boolean }): RegistryItem {
  return {
    kind: 'skill',
    id: s.id,
    name: s.name,
    display_name: s.display_name || s.name,
    description: s.description || '',
    source: s.source || '',
    category: s.category || 'general',
    repository_url: s.repository_url || '',
    stars: s.stars || 0,
    verified: false,
    icon_url: s.icon_url || '',
    skill_format: s.skill_format,
    tier: s.tier,
    pinned: s.pinned,
  };
}

function toolToItem(t: ToolItem): RegistryItem {
  return {
    kind: 'tool',
    id: t.id,
    name: t.name,
    display_name: t.name,
    description: t.description || '',
    source: t.source || 'organization',
    category: t.category || 'general',
    repository_url: '',
    stars: 0,
    verified: t.status === 'approved' || t.status === 'published',
    icon_url: '',
    tool_type: t.tool_type,
    endpoint_config: t.endpoint_config ?? null,
  };
}

// ── Page ─────────────────────────────────────────────────────────

function ExternalRegistryPage() {
  const user = useAppStore((s) => s.user);
  const isAdmin = (user?.role_level ?? 99) <= 0;
  const queryClient = useQueryClient();

  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  useEffect(() => {
    const id = setTimeout(() => setDebouncedSearch(search), 300);
    return () => clearTimeout(id);
  }, [search]);
  const [typeFilter, setTypeFilter] = useState<ItemType>('all');
  const [selectedSources, setSelectedSources] = useState<Set<string> | null>(null); // null = all selected
  const [detailItem, setDetailItem] = useState<RegistryItem | undefined>();

  // Fetch all three
  const { data: mcpData, isLoading: mcpLoading } = useMCPServers({ q: debouncedSearch, limit: 200 });
  const { data: skillData, isLoading: skillLoading } = useSkillCatalog({ q: debouncedSearch, limit: 200 });
  const { data: toolData, isLoading: toolLoading } = useToolMarketplace({ query: debouncedSearch || undefined, limit: 200 });

  // Kick off SSE live-search when the cached hit count looks thin.  The
  // backend itself also merges on-demand into /resources/mcp-servers once
  // the stream has populated the on-demand cache, so these are additive.
  const cachedMcpCount = mcpData?.servers?.length ?? 0;
  const cachedSkillCount = skillData?.skills?.length ?? 0;
  const mcpStreamEnabled = debouncedSearch.length >= 2 && cachedMcpCount < 5;
  const skillStreamEnabled = debouncedSearch.length >= 2 && cachedSkillCount < 5;
  const { items: streamedMcp } = useCatalogSearchStream<MCPServer>(
    '/api/v1/resources/mcp-servers/search-stream',
    debouncedSearch,
    mcpStreamEnabled,
  );
  const { items: streamedSkills } = useCatalogSearchStream<AgentSkill>(
    '/api/v1/resources/skills/search-stream',
    debouncedSearch,
    skillStreamEnabled,
  );

  const recordMcpSelection = useRecordMCPSelection();

  // Detail queries — use item.id for MCP (handles npm:/pypi: prefixed IDs), name for skills
  const { data: mcpDetail, isLoading: mcpDetailLoading, error: mcpDetailError } = useMCPServerDetail(
    detailItem?.kind === 'mcp_server' ? detailItem.id : undefined,
  );
  const { data: skillDetail, isLoading: skillDetailLoading, error: skillDetailError } = useSkillDetail(
    // Pass id (unique) rather than name — community-repo skills have names
    // like `skills/design-sprint` which fail the router without :path.
    detailItem?.kind === 'skill' ? detailItem.id : undefined,
  );

  const syncMCP = useSyncMCPCatalog();
  const syncSkills = useSyncSkillCatalog();
  const { data: mcpSyncStatus } = useMCPSyncStatus();
  const { data: skillSyncStatus } = useSkillSyncStatus();

  const isLoading = mcpLoading || skillLoading || toolLoading;

  const lastSyncedAt = useMemo(() => {
    const candidates = [mcpSyncStatus?.last_synced_at, skillSyncStatus?.last_synced_at]
      .filter((t): t is string => !!t)
      .sort();
    return candidates.length ? candidates[candidates.length - 1] : null;
  }, [mcpSyncStatus, skillSyncStatus]);

  const formatRelative = (iso: string | null): string => {
    if (!iso) return 'never';
    const dt = new Date(iso);
    const diff = Date.now() - dt.getTime();
    if (diff < 0 || isNaN(diff)) return dt.toLocaleString();
    const mins = Math.floor(diff / 60_000);
    if (mins < 1) return 'just now';
    if (mins < 60) return `${mins} min ago`;
    const hrs = Math.floor(mins / 60);
    if (hrs < 24) return `${hrs}h ago`;
    const days = Math.floor(hrs / 24);
    return `${days}d ago`;
  };

  const formatDiffToast = (label: string, res: SyncResult | undefined): string => {
    if (!res) return `${label}: no response`;
    const parts: string[] = [];
    if (res.added) parts.push(`+${res.added} added`);
    if (res.updated) parts.push(`${res.updated} updated`);
    if (res.removed) parts.push(`-${res.removed} removed`);
    if (!parts.length) parts.push('no changes');
    return `${label}: ${parts.join(', ')} (${(res.elapsed_ms / 1000).toFixed(1)}s, ${res.total} total)`;
  };

  // Normalize source key for grouping
  const normalizeSource = (src: string) => src.startsWith('github:') ? 'github' : src;

  // Merge into unified list (before source filter)
  const allItems: RegistryItem[] = useMemo(() => {
    const mcpItems = (mcpData?.servers ?? []).map(mcpToItem);
    const skillItems = (skillData?.skills ?? []).map(skillToItem);
    const toolItems = (toolData?.items ?? []).map(toolToItem);

    // Splice in live-streamed on-demand hits (Tier 2) that aren't already in
    // Tier 1.  Stream items are tagged tier=2 server-side.
    const existingMcpIds = new Set(mcpItems.map((i) => i.id));
    const extraMcp = (streamedMcp ?? [])
      .filter((s) => s.id && !existingMcpIds.has(s.id))
      .map(mcpToItem);

    const existingSkillIds = new Set(skillItems.map((i) => i.id));
    const extraSkills = (streamedSkills ?? [])
      .filter((s) => s.id && !existingSkillIds.has(s.id))
      .map(skillToItem);

    const mcpMerged = [...mcpItems, ...extraMcp];
    const skillMerged = [...skillItems, ...extraSkills];

    let merged = [...mcpMerged, ...skillMerged, ...toolItems];
    if (typeFilter === 'mcp_server') merged = mcpMerged;
    if (typeFilter === 'skill') merged = skillMerged;
    if (typeFilter === 'tool') merged = toolItems;
    return merged;
  }, [mcpData, skillData, toolData, streamedMcp, streamedSkills, typeFilter]);

  // Source counts (from all items, not filtered)
  const sourceCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const item of allItems) {
      const src = normalizeSource(item.source);
      counts[src] = (counts[src] || 0) + 1;
    }
    return counts;
  }, [allItems]);

  // Apply source filter
  const items = useMemo(() => {
    if (!selectedSources) return allItems; // null = show all
    return allItems.filter((item) => selectedSources.has(normalizeSource(item.source)));
  }, [allItems, selectedSources]);

  const toggleSource = (src: string) => {
    const allKeys = Object.keys(sourceCounts);
    setSelectedSources((prev) => {
      // If nothing selected yet (null = all), start with all-except-this
      if (!prev) {
        const next = new Set(allKeys);
        next.delete(src);
        return next.size === 0 ? null : next;
      }
      const next = new Set(prev);
      if (next.has(src)) {
        next.delete(src);
      } else {
        next.add(src);
      }
      // If all are selected again, reset to null
      return next.size === allKeys.length ? null : next.size === 0 ? null : next;
    });
  };

  const handleSyncAll = async () => {
    try {
      const [mcpResult, skillResult] = await Promise.all([
        syncMCP.mutateAsync({ limit: 300 }),
        syncSkills.mutateAsync(undefined),
      ]);
      const msg = [formatDiffToast('MCP', mcpResult), formatDiffToast('Skills', skillResult)].join(' · ');
      message.success(msg);
      queryClient.invalidateQueries({ queryKey: ['mcp-servers', 'sync-status'] });
      queryClient.invalidateQueries({ queryKey: ['skill-catalog', 'sync-status'] });
    } catch (err: any) {
      const status = err?.response?.status;
      const detail = err?.response?.data?.detail;
      if (status === 409) {
        message.warning(detail || 'A sync is already in progress — please wait');
      } else if (status === 403) {
        message.error(detail || 'Admin access required to refresh the registry');
      } else {
        message.error(detail || err?.message || 'Sync failed — check server logs');
      }
    }
  };

  const handleAddToCatalog = async (item: RegistryItem) => {
    try {
      await apiClient.post('/api/v1/admin/catalog/import', {
        items: [{
          resource_type: item.kind,
          resource_id: item.name,
          resource_name: item.display_name || item.name,
          description: item.description?.slice(0, 200) || '',
          category: item.category || item.kind,
        }],
      });
      message.success(`"${item.display_name || item.name}" added to Resource Catalog`);
      queryClient.invalidateQueries({ queryKey: ['admin', 'catalog'] });
      // Fire-and-forget: bump the promotion counter so frequently-picked
      // on-demand items auto-surface into Tier 1 next sync.
      if (item.kind === 'mcp_server') {
        recordMcpSelection.mutate(item.id);
      }
    } catch (err: any) {
      message.error(err?.response?.data?.detail || 'Failed to import');
    }
  };

  return (
    <div>
      <PageHeader
        title="External Registry"
        subtitle={`${items.length} of ${allItems.length} items from ${Object.keys(sourceCounts).length} sources`}
        extra={
          <Space size={8} align="center">
            <Tooltip
              title={
                <div>
                  {[...(mcpSyncStatus?.sources ?? []), ...(skillSyncStatus?.sources ?? [])].length === 0 ? (
                    'No sync recorded yet.'
                  ) : (
                    <>
                      <div style={{ fontWeight: 600, marginBottom: 4 }}>Per-source last sync</div>
                      {(mcpSyncStatus?.sources ?? []).map((s) => (
                        <div key={`mcp-${s.source}`}>
                          mcp/{s.source}: {s.last_synced_at ? formatRelative(s.last_synced_at) : 'never'} ({s.count})
                        </div>
                      ))}
                      {(skillSyncStatus?.sources ?? []).map((s) => (
                        <div key={`skill-${s.source}`}>
                          skill/{s.source}: {s.last_synced_at ? formatRelative(s.last_synced_at) : 'never'} ({s.count})
                        </div>
                      ))}
                    </>
                  )}
                </div>
              }
            >
              <Text type="secondary" style={{ fontSize: 12 }}>
                <ClockCircleOutlined /> Last synced: {formatRelative(lastSyncedAt)}
              </Text>
            </Tooltip>
            {isAdmin ? (
              <Button
                icon={<CloudSyncOutlined />}
                onClick={handleSyncAll}
                loading={syncMCP.isPending || syncSkills.isPending}
                type="primary"
              >
                Refresh
              </Button>
            ) : (
              <Tooltip title="Only admins can trigger a registry refresh">
                <Button icon={<CloudSyncOutlined />} disabled>
                  Refresh
                </Button>
              </Tooltip>
            )}
          </Space>
        }
      />

      {/* Filters */}
      <div style={{ display: 'flex', gap: 16, marginBottom: 20, flexWrap: 'wrap', alignItems: 'center' }}>
        <Segmented
          value={typeFilter}
          onChange={(v) => setTypeFilter(v as ItemType)}
          options={[
            { label: `All (${(mcpData?.servers?.length ?? 0) + (skillData?.skills?.length ?? 0) + (toolData?.items?.length ?? 0)})`, value: 'all', icon: <AppstoreOutlined /> },
            { label: `MCP Servers (${mcpData?.servers?.length ?? 0})`, value: 'mcp_server', icon: <ApiOutlined /> },
            { label: `Agent Skills (${skillData?.skills?.length ?? 0})`, value: 'skill', icon: <BookOutlined /> },
            { label: `Tools (${toolData?.items?.length ?? 0})`, value: 'tool', icon: <ToolOutlined /> },
          ]}
        />
        <Input
          prefix={<SearchOutlined style={{ color: '#bfbfbf' }} />}
          placeholder="Search by name or description..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          allowClear
          style={{ maxWidth: 400, flex: 1 }}
        />
      </div>

      {/* Source checkboxes */}
      <div style={{ marginBottom: 16, display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
        <span style={{ fontSize: 13, color: '#8c8c8c' }}>Sources:</span>
        {Object.entries(sourceCounts)
          .sort((a, b) => b[1] - a[1])
          .map(([src, count]) => {
            const checked = !selectedSources || selectedSources.has(src);
            return (
              <Checkbox
                key={src}
                checked={checked}
                onChange={() => toggleSource(src)}
                style={{ fontSize: 13 }}
              >
                <Tag
                  color={checked ? sourceColor(src) : undefined}
                  style={{ margin: 0, opacity: checked ? 1 : 0.45 }}
                >
                  {src} ({count})
                </Tag>
              </Checkbox>
            );
          })}
      </div>

      {/* Grid */}
      {isLoading ? (
        <Spin style={{ display: 'block', margin: '60px auto' }} />
      ) : items.length === 0 ? (
        <Card>
          <Empty
            description={
              search
                ? 'No items match your search'
                : isAdmin
                ? 'No items cached. Click "Sync Now" to pull from registries.'
                : 'No items cached yet. Ask an admin to run a registry sync.'
            }
          >
            {!search && isAdmin && (
              <Button type="primary" icon={<CloudSyncOutlined />} onClick={handleSyncAll}>
                Sync Now
              </Button>
            )}
          </Empty>
        </Card>
      ) : (
        <Row gutter={[16, 16]}>
          {items.map((item) => (
            <Col xs={24} sm={12} lg={8} xl={6} key={`${item.kind}:${item.id}`}>
              <Card
                size="small"
                hoverable
                onClick={() => setDetailItem(item)}
                style={{ cursor: 'pointer', height: '100%' }}
              >
                <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
                  {item.icon_url ? (
                    <img
                      src={item.icon_url}
                      alt=""
                      style={{ width: 36, height: 36, borderRadius: 8, objectFit: 'cover' }}
                    />
                  ) : (
                    <div
                      style={{
                        width: 36,
                        height: 36,
                        borderRadius: 8,
                        background: item.kind === 'mcp_server'
                          ? `${sourceColor(item.source)}15`
                          : item.kind === 'tool'
                          ? '#722ed115'
                          : `${CAT_COLORS[item.category] || '#8c8c8c'}15`,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                      }}
                    >
                      {item.kind === 'mcp_server' ? (
                        <ApiOutlined style={{ color: sourceColor(item.source), fontSize: 16 }} />
                      ) : item.kind === 'tool' ? (
                        <ToolOutlined style={{ color: '#722ed1', fontSize: 16 }} />
                      ) : (
                        <BookOutlined style={{ color: CAT_COLORS[item.category] || '#8c8c8c', fontSize: 16 }} />
                      )}
                    </div>
                  )}
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginBottom: 2 }}>
                      <Text strong ellipsis style={{ fontSize: 13 }}>
                        {item.display_name || item.name}
                      </Text>
                      {item.verified && (
                        <CheckCircleOutlined style={{ color: '#52c41a', fontSize: 12 }} />
                      )}
                    </div>
                    <Paragraph
                      type="secondary"
                      style={{ fontSize: 11, marginBottom: 6 }}
                      ellipsis={{ rows: 2 }}
                    >
                      {item.description || 'No description'}
                    </Paragraph>
                    <Space size={4} wrap>
                      {/* Type badge */}
                      <Tag
                        color={item.kind === 'mcp_server' ? 'blue' : item.kind === 'tool' ? 'purple' : 'green'}
                        style={{ fontSize: 10, margin: 0 }}
                      >
                        {item.kind === 'mcp_server' ? 'MCP' : item.kind === 'tool' ? 'Tool' : 'Skill'}
                      </Tag>
                      {/* Tier badge (Pinned / Popular / On-demand) */}
                      <TierBadge tier={item.tier} pinned={item.pinned} />
                      {/* Source */}
                      <Tag
                        color={sourceColor(item.source)}
                        style={{ fontSize: 10, margin: 0 }}
                      >
                        {sourceLabel(item.source)}
                      </Tag>
                      {/* Category for skills */}
                      {item.kind === 'skill' && item.category && (
                        <Tag
                          color={CAT_COLORS[item.category]}
                          style={{ fontSize: 10, margin: 0 }}
                        >
                          {item.category}
                        </Tag>
                      )}
                      {/* Transport for MCP */}
                      {item.kind === 'mcp_server' && item.transport && (
                        <Tag style={{ fontSize: 10, margin: 0 }}>{item.transport}</Tag>
                      )}
                      {/* Tool type for tools */}
                      {item.kind === 'tool' && item.tool_type && (
                        <Tag style={{ fontSize: 10, margin: 0 }}>{item.tool_type}</Tag>
                      )}
                      {item.kind === 'tool' && item.category && (
                        <Tag
                          color={CAT_COLORS[item.category]}
                          style={{ fontSize: 10, margin: 0 }}
                        >
                          {item.category}
                        </Tag>
                      )}
                      {item.stars > 0 && (
                        <Tag icon={<StarOutlined />} style={{ fontSize: 10, margin: 0 }}>
                          {item.stars > 999 ? `${(item.stars / 1000).toFixed(1)}k` : item.stars}
                        </Tag>
                      )}
                      {(item.tool_count ?? 0) > 0 && (
                        <Tag icon={<ToolOutlined />} style={{ fontSize: 10, margin: 0 }}>
                          {item.tool_count} tools
                        </Tag>
                      )}
                    </Space>
                  </div>
                </div>
              </Card>
            </Col>
          ))}
        </Row>
      )}

      {/* ── Detail Drawer ── */}
      <Drawer
        title={
          detailItem ? (
            <Space>
              {detailItem.kind === 'mcp_server' ? (
                <ApiOutlined style={{ color: sourceColor(detailItem.source) }} />
              ) : detailItem.kind === 'tool' ? (
                <ToolOutlined style={{ color: '#722ed1' }} />
              ) : (
                <BookOutlined style={{ color: CAT_COLORS[detailItem.category] || '#1677ff' }} />
              )}
              {detailItem.display_name || detailItem.name}
              <Tag color={detailItem.kind === 'mcp_server' ? 'blue' : detailItem.kind === 'tool' ? 'purple' : 'green'}>
                {detailItem.kind === 'mcp_server' ? 'MCP Server' : detailItem.kind === 'tool' ? 'Gateway Tool' : 'Agent Skill'}
              </Tag>
              {detailItem.verified && (
                <Tag color="success" icon={<CheckCircleOutlined />}>Verified</Tag>
              )}
            </Space>
          ) : (
            'Loading...'
          )
        }
        open={!!detailItem}
        onClose={() => setDetailItem(undefined)}
        width={600}
        extra={
          isAdmin && detailItem && (
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => handleAddToCatalog(detailItem)}
            >
              Add to Catalog
            </Button>
          )
        }
      >
        {/* MCP Server Detail */}
        {detailItem?.kind === 'mcp_server' && (
          mcpDetailLoading ? <Spin /> : mcpDetailError ? (
            <Alert type="warning" message="Could not load full details" description="Showing cached info. The detail API may not be available for this source." showIcon style={{ marginBottom: 16 }} />
          ) : mcpDetail ? (
            <Tabs
              items={[
                {
                  key: 'overview',
                  label: 'Overview',
                  children: (
                    <>
                      <Paragraph>{mcpDetail.description}</Paragraph>
                      <Descriptions column={1} size="small" bordered style={{ marginTop: 16 }}>
                        <Descriptions.Item label="Source">
                          <Tag color={sourceColor(mcpDetail.source_registry)}>{mcpDetail.source_registry}</Tag>
                        </Descriptions.Item>
                        <Descriptions.Item label="Transport">
                          <Tag>{mcpDetail.transport}</Tag>
                        </Descriptions.Item>
                        {mcpDetail.endpoint_url && (
                          <Descriptions.Item label="Endpoint">
                            <Text copyable style={{ fontSize: 11 }}>{mcpDetail.endpoint_url}</Text>
                          </Descriptions.Item>
                        )}
                        {mcpDetail.install_command && (
                          <Descriptions.Item label="Install">
                            <Text code copyable style={{ fontSize: 11 }}>{mcpDetail.install_command}</Text>
                          </Descriptions.Item>
                        )}
                        {mcpDetail.repository_url && (
                          <Descriptions.Item label="Repository">
                            <a href={mcpDetail.repository_url} target="_blank" rel="noopener noreferrer">
                              <LinkOutlined /> {mcpDetail.repository_url.replace('https://', '').slice(0, 60)}
                            </a>
                          </Descriptions.Item>
                        )}
                        {mcpDetail.version && (
                          <Descriptions.Item label="Version">{mcpDetail.version}</Descriptions.Item>
                        )}
                        <Descriptions.Item label="Stars">{mcpDetail.stars || 0}</Descriptions.Item>
                      </Descriptions>
                    </>
                  ),
                },
                {
                  key: 'tools',
                  label: (
                    <span>
                      <ToolOutlined /> Tools ({mcpDetail.tools?.length || 0})
                    </span>
                  ),
                  children: mcpDetail.tools?.length ? (
                    <Table
                      dataSource={mcpDetail.tools}
                      rowKey="name"
                      size="small"
                      pagination={false}
                      columns={[
                        {
                          title: 'Tool',
                          dataIndex: 'name',
                          render: (v: string) => <Text strong code>{v}</Text>,
                        },
                        { title: 'Description', dataIndex: 'description', ellipsis: true },
                        {
                          title: 'Schema',
                          key: 'schema',
                          width: 60,
                          render: (_: any, r: any) =>
                            r.input_schema && Object.keys(r.input_schema).length > 0 ? (
                              <Tag color="blue"><CodeOutlined /></Tag>
                            ) : null,
                        },
                      ]}
                    />
                  ) : (
                    <Empty
                      description="No tool definitions available. Tools will be discovered when the server is connected."
                      image={Empty.PRESENTED_IMAGE_SIMPLE}
                    />
                  ),
                },
                ...(mcpDetail.readme
                  ? [{
                      key: 'readme',
                      label: 'Documentation',
                      children: (
                        <div style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>
                          {mcpDetail.readme.slice(0, 3000)}
                        </div>
                      ),
                    }]
                  : []),
              ]}
            />
          ) : (
            <Empty />
          )
        )}

        {/* Skill Detail */}
        {detailItem?.kind === 'skill' && (
          skillDetailLoading ? <Spin /> : skillDetailError ? (
            <Alert type="warning" message="Could not load full details" description="Showing cached info. The skill may not have detail content available." showIcon style={{ marginBottom: 16 }} />
          ) : skillDetail ? (
            <Tabs
              items={[
                {
                  key: 'overview',
                  label: 'Overview',
                  children: (
                    <>
                      <Paragraph>{skillDetail.description}</Paragraph>
                      <Descriptions column={1} size="small" bordered style={{ marginTop: 16 }}>
                        <Descriptions.Item label="Format">
                          <Tag><FileMarkdownOutlined /> {skillDetail.skill_format || 'SKILL.md'}</Tag>
                        </Descriptions.Item>
                        <Descriptions.Item label="Category">
                          <Tag color={CAT_COLORS[skillDetail.category]}>{skillDetail.category}</Tag>
                        </Descriptions.Item>
                        <Descriptions.Item label="Source">
                          <Tag color={sourceColor(skillDetail.source)}>{sourceLabel(skillDetail.source)}</Tag>
                        </Descriptions.Item>
                        {skillDetail.repository_url && (
                          <Descriptions.Item label="Repository">
                            <a href={skillDetail.repository_url} target="_blank" rel="noopener noreferrer">
                              <LinkOutlined /> View on GitHub
                            </a>
                          </Descriptions.Item>
                        )}
                        {(skillDetail.stars ?? 0) > 0 && (
                          <Descriptions.Item label="Stars">{skillDetail.stars}</Descriptions.Item>
                        )}
                      </Descriptions>
                    </>
                  ),
                },
                ...(skillDetail.skill_md_content
                  ? [{
                      key: 'skillmd',
                      label: (
                        <span><FileMarkdownOutlined /> SKILL.md</span>
                      ),
                      children: (
                        <div style={{ maxHeight: 500, overflowY: 'auto', padding: '0 4px' }}>
                          <Markdown>{skillDetail.skill_md_content.slice(0, 5000)}</Markdown>
                        </div>
                      ),
                    }]
                  : []),
                ...(skillDetail.files?.length
                  ? [{
                      key: 'files',
                      label: (
                        <span><FolderOutlined /> Files ({skillDetail.files.length})</span>
                      ),
                      children: (
                        <div>
                          {skillDetail.files.map((f) => (
                            <div
                              key={f.name}
                              style={{
                                display: 'flex',
                                justifyContent: 'space-between',
                                alignItems: 'center',
                                padding: '6px 0',
                                borderBottom: '1px solid #f0f0f0',
                              }}
                            >
                              <Space>
                                {f.type === 'dir' ? (
                                  <FolderOutlined />
                                ) : f.name.endsWith('.py') ? (
                                  <CodeOutlined />
                                ) : (
                                  <FileMarkdownOutlined />
                                )}
                                <a href={f.url} target="_blank" rel="noopener noreferrer">
                                  {f.name}
                                </a>
                              </Space>
                              {f.size > 0 && (
                                <Text type="secondary" style={{ fontSize: 11 }}>
                                  {(f.size / 1024).toFixed(1)} KB
                                </Text>
                              )}
                            </div>
                          ))}
                        </div>
                      ),
                    }]
                  : []),
              ]}
            />
          ) : (
            <Empty />
          )
        )}

        {/* Tool Detail */}
        {detailItem?.kind === 'tool' && (
          <div>
            <Paragraph>{detailItem.description}</Paragraph>
            <Descriptions column={1} size="small" bordered style={{ marginTop: 16 }}>
              <Descriptions.Item label="Type">
                <Tag color="purple">{detailItem.tool_type || 'api_call'}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="Category">
                <Tag color={CAT_COLORS[detailItem.category]}>{detailItem.category}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="Source">
                <Tag color={sourceColor(detailItem.source)}>{sourceLabel(detailItem.source)}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="Status">
                <Tag color={detailItem.verified ? 'success' : 'default'}>
                  {detailItem.verified ? 'Approved' : 'Pending'}
                </Tag>
              </Descriptions.Item>
            </Descriptions>
            {detailItem.endpoint_config && Object.keys(detailItem.endpoint_config).length > 0 && (
              <div style={{ marginTop: 16 }}>
                <Text strong style={{ display: 'block', marginBottom: 8 }}>Endpoint Configuration</Text>
                <pre
                  style={{
                    fontSize: 12,
                    background: '#f9fafb',
                    padding: 10,
                    borderRadius: 4,
                    maxHeight: 200,
                    overflow: 'auto',
                    margin: 0,
                  }}
                >
                  {JSON.stringify(detailItem.endpoint_config, null, 2)}
                </pre>
              </div>
            )}
          </div>
        )}
      </Drawer>
    </div>
  );
}

export default ExternalRegistryPage;
