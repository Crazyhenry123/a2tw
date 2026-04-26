import React, { useMemo, useState } from 'react';
import {
  Badge, Card, Checkbox, Descriptions, Drawer, Empty, Input, Space, Spin, Tag, Typography,
} from 'antd';
import {
  CheckCircleFilled, CloseCircleOutlined, SearchOutlined, InfoCircleOutlined,
  BookOutlined, RobotOutlined, AppstoreOutlined, ToolOutlined,
  CloudServerOutlined, ThunderboltOutlined,
} from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { apiClient } from '@a2tw/api-client';
import { useQuery } from '@tanstack/react-query';

const { Text } = Typography;

/* ---- types ---- */
interface CatalogItem {
  catalog_id: string;
  resource_type: string;
  resource_id: string;
  resource_name: string;
  description: string;
  category: string;
  catalog_status: string;
  dept_enabled: boolean;
  dept_enabled_at: string | null;
}

interface CatalogResponse {
  department: string;
  total: number;
  enabled: number;
  items: CatalogItem[];
}

interface ResourceDetail {
  id: string;
  resource_type: string;
  resource_id: string;
  resource_name: string;
  description: string;
  category: string;
  status: string;
  created_at: string;
  detail: Record<string, any>;
}

/* ---- constants ---- */
const TYPE_META: Record<string, { label: string; color: string; bg: string; icon: React.ReactNode }> = {
  skill:           { label: 'Skill',          color: '#3B82F6', bg: '#EFF6FF', icon: <ThunderboltOutlined /> },
  mcp_server:      { label: 'MCP Server',     color: '#8B5CF6', bg: '#F5F3FF', icon: <CloudServerOutlined /> },
  tool:            { label: 'Tool',           color: '#06B6D4', bg: '#ECFEFF', icon: <ToolOutlined /> },
  model:           { label: 'Model',          color: '#22C55E', bg: '#F0FDF4', icon: <RobotOutlined /> },
  knowledge_base:  { label: 'Knowledge Base', color: '#F59E0B', bg: '#FFFBEB', icon: <BookOutlined /> },
};

const ALL_TYPES = Object.keys(TYPE_META);

/* ---- component ---- */
function ResourceCatalogPage() {
  const [search, setSearch] = useState('');
  const [selectedTypes, setSelectedTypes] = useState<string[]>([]);
  const [showEnabledOnly, setShowEnabledOnly] = useState(false);
  const [detailItem, setDetailItem] = useState<CatalogItem | null>(null);

  /* ---- data ---- */
  const { data, isLoading } = useQuery({
    queryKey: ['user', 'resource-catalog'],
    queryFn: () => apiClient.get<CatalogResponse>('/api/v1/profile/resources/catalog').then((r) => r.data),
  });

  const { data: kbData } = useQuery({
    queryKey: ['user', 'dept-knowledge-bases'],
    queryFn: () =>
      apiClient.get<{ department: string; total: number; items: { id: string; name: string; description: string; source_type: string; status: string; created_at: string }[] }>(
        '/api/v1/profile/resources/knowledge-bases',
      ).then((r) => r.data).catch(() => ({ department: '', total: 0, items: [] })),
  });

  const { data: detailData, isLoading: detailLoading } = useQuery({
    queryKey: ['dept', 'catalog', detailItem?.catalog_id],
    queryFn: () => apiClient.get<ResourceDetail>(`/api/v1/profile/resources/catalog/${detailItem!.catalog_id}`).then((r) => r.data),
    enabled: !!detailItem,
  });

  /* merge dept KBs into catalog */
  const allItems = useMemo(() => {
    const catalogItems = data?.items ?? [];
    const deptKBs = (kbData?.items ?? []).map((kb): CatalogItem => ({
      catalog_id: kb.id,
      resource_type: 'knowledge_base',
      resource_id: kb.id,
      resource_name: kb.name,
      description: kb.description || '',
      category: kb.source_type || 'knowledge_base',
      catalog_status: 'active',
      dept_enabled: true,
      dept_enabled_at: kb.created_at || null,
    }));
    const existingIds = new Set(catalogItems.filter((i) => i.resource_type === 'knowledge_base').map((i) => i.resource_id));
    return [...catalogItems, ...deptKBs.filter((kb) => !existingIds.has(kb.resource_id))];
  }, [data, kbData]);

  /* filtering */
  const filtered = useMemo(() => {
    let result = allItems;
    if (selectedTypes.length > 0) {
      result = result.filter((i) => selectedTypes.includes(i.resource_type));
    }
    if (showEnabledOnly) {
      result = result.filter((i) => i.dept_enabled);
    }
    if (search.trim()) {
      const q = search.toLowerCase();
      result = result.filter(
        (i) =>
          i.resource_name.toLowerCase().includes(q) ||
          (i.description || '').toLowerCase().includes(q) ||
          (i.category || '').toLowerCase().includes(q),
      );
    }
    return result;
  }, [allItems, selectedTypes, showEnabledOnly, search]);

  /* counts */
  const typeCounts = useMemo(() => {
    const counts: Record<string, { total: number; enabled: number }> = {};
    ALL_TYPES.forEach((t) => { counts[t] = { total: 0, enabled: 0 }; });
    allItems.forEach((i) => {
      if (counts[i.resource_type]) {
        counts[i.resource_type].total++;
        if (i.dept_enabled) counts[i.resource_type].enabled++;
      }
    });
    return counts;
  }, [allItems]);

  const totalEnabled = allItems.filter((i) => i.dept_enabled).length;

  if (isLoading) {
    return (
      <div>
        <PageHeader title="Resource Catalog" subtitle="Resources available to your department" />
        <Spin size="large" style={{ display: 'block', margin: '64px auto' }} />
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="Resource Catalog"
        subtitle={`${data?.department ?? ''} — ${totalEnabled} of ${allItems.length} resources enabled`}
      />

      {/* ── Summary strip ── */}
      <div style={{ display: 'flex', background: '#fff', border: '1px solid #f0f0f0', borderRadius: 8, marginBottom: 16, overflow: 'hidden' }}>
        {ALL_TYPES.map((t) => {
          const meta = TYPE_META[t];
          const c = typeCounts[t];
          const isSelected = selectedTypes.includes(t);
          return (
            <div
              key={t}
              onClick={() => {
                setSelectedTypes((prev) =>
                  prev.includes(t) ? prev.filter((x) => x !== t) : [...prev, t],
                );
              }}
              style={{
                flex: 1, padding: '12px 16px', borderRight: '1px solid #f0f0f0',
                textAlign: 'center', cursor: 'pointer', transition: 'background 0.15s',
                background: isSelected ? meta.bg : '#fff',
              }}
            >
              <div style={{ fontSize: 18, color: meta.color, marginBottom: 2 }}>{meta.icon}</div>
              <div style={{ fontSize: 11, color: '#9ca3af', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                {meta.label}
              </div>
              <div style={{ fontSize: 18, fontWeight: 700, color: meta.color }}>
                {c.enabled}<span style={{ fontSize: 12, fontWeight: 400, color: '#9ca3af' }}> / {c.total}</span>
              </div>
            </div>
          );
        })}
      </div>

      {/* ── Toolbar ── */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
        <Input
          placeholder="Search resources..."
          prefix={<SearchOutlined style={{ color: '#bfbfbf' }} />}
          allowClear
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          style={{ width: 300 }}
        />
        <Checkbox
          checked={showEnabledOnly}
          onChange={(e) => setShowEnabledOnly(e.target.checked)}
        >
          Enabled only
        </Checkbox>
        {selectedTypes.length > 0 && (
          <Tag closable onClose={() => setSelectedTypes([])} style={{ margin: 0 }}>
            {selectedTypes.map((t) => TYPE_META[t]?.label).join(', ')}
          </Tag>
        )}
        <div style={{ flex: 1 }} />
        <Text type="secondary" style={{ fontSize: 12 }}>
          {filtered.length} resource{filtered.length !== 1 ? 's' : ''}
        </Text>
      </div>

      {/* ── Resource list ── */}
      {filtered.length === 0 ? (
        <Card style={{ textAlign: 'center', padding: 48 }}>
          <Empty description="No resources match your filters" image={Empty.PRESENTED_IMAGE_SIMPLE} />
        </Card>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {filtered.map((item) => {
            const meta = TYPE_META[item.resource_type] || TYPE_META.skill;
            return (
              <div
                key={`${item.resource_type}-${item.resource_id}`}
                onClick={() => setDetailItem(item)}
                style={{
                  display: 'flex', alignItems: 'center', gap: 12,
                  padding: '12px 16px', background: '#fff', borderRadius: 8,
                  border: '1px solid #f0f0f0', cursor: 'pointer',
                  transition: 'border-color 0.15s, box-shadow 0.15s',
                }}
                onMouseEnter={(e) => {
                  (e.currentTarget as HTMLElement).style.borderColor = '#d1d5db';
                  (e.currentTarget as HTMLElement).style.boxShadow = '0 1px 4px rgba(0,0,0,0.06)';
                }}
                onMouseLeave={(e) => {
                  (e.currentTarget as HTMLElement).style.borderColor = '#f0f0f0';
                  (e.currentTarget as HTMLElement).style.boxShadow = 'none';
                }}
              >
                {/* status indicator */}
                {item.dept_enabled ? (
                  <CheckCircleFilled style={{ color: '#22C55E', fontSize: 16, flexShrink: 0 }} />
                ) : (
                  <CloseCircleOutlined style={{ color: '#d1d5db', fontSize: 16, flexShrink: 0 }} />
                )}

                {/* type badge */}
                <div style={{
                  padding: '2px 10px', borderRadius: 4, fontSize: 11, fontWeight: 600,
                  color: meta.color, background: meta.bg, whiteSpace: 'nowrap',
                }}>
                  {meta.label}
                </div>

                {/* name + description */}
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontWeight: 500, fontSize: 13 }}>{item.resource_name}</div>
                  {item.description && (
                    <div style={{ fontSize: 12, color: '#9ca3af', marginTop: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {item.description}
                    </div>
                  )}
                </div>

                {/* category */}
                {item.category && <Tag style={{ margin: 0, fontSize: 11 }}>{item.category}</Tag>}

                {/* detail icon */}
                <InfoCircleOutlined style={{ color: '#bfbfbf', fontSize: 14, flexShrink: 0 }} />
              </div>
            );
          })}
        </div>
      )}

      {/* ── Detail Drawer ── */}
      <Drawer
        title={
          detailItem ? (
            <Space>
              <span style={{ color: TYPE_META[detailItem.resource_type]?.color, fontSize: 18 }}>
                {TYPE_META[detailItem.resource_type]?.icon}
              </span>
              {detailItem.resource_name}
            </Space>
          ) : 'Resource Detail'
        }
        open={!!detailItem}
        onClose={() => setDetailItem(null)}
        width={500}
      >
        {detailItem && (
          <div>
            {/* Basic info — always available from catalog data */}
            <Descriptions column={1} size="small" bordered style={{ marginBottom: 20 }}>
              <Descriptions.Item label="Type">
                <Tag color={TYPE_META[detailItem.resource_type]?.color}>
                  {TYPE_META[detailItem.resource_type]?.label}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label="Name">{detailItem.resource_name}</Descriptions.Item>
              <Descriptions.Item label="Description">{detailItem.description || '—'}</Descriptions.Item>
              {detailItem.category && (
                <Descriptions.Item label="Category"><Tag>{detailItem.category}</Tag></Descriptions.Item>
              )}
              <Descriptions.Item label="Status">
                {detailItem.dept_enabled ? (
                  <Tag color="success" icon={<CheckCircleFilled />}>Enabled</Tag>
                ) : (
                  <Tag>Not enabled</Tag>
                )}
              </Descriptions.Item>
              {detailItem.dept_enabled_at && (
                <Descriptions.Item label="Enabled Since">
                  {new Date(detailItem.dept_enabled_at).toLocaleDateString()}
                </Descriptions.Item>
              )}
              <Descriptions.Item label="Resource ID">
                <Text copyable style={{ fontSize: 12 }}>{detailItem.resource_id}</Text>
              </Descriptions.Item>
            </Descriptions>

            {/* Enriched detail from backend */}
            {detailLoading && <Spin style={{ display: 'block', margin: '20px auto' }} />}
            {detailData?.detail && Object.keys(detailData.detail).length > 0 && (
              <div>
                <Text strong style={{ fontSize: 13, textTransform: 'uppercase', color: '#6b7280', letterSpacing: '0.04em' }}>
                  Extended Details
                </Text>
                <Descriptions column={1} size="small" bordered style={{ marginTop: 8 }}>
                  {Object.entries(detailData.detail).map(([key, value]) => {
                    if (value === null || value === undefined) return null;
                    const label = key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
                    let display: React.ReactNode;
                    if (Array.isArray(value)) {
                      display = <Space wrap>{value.map((v, i) => <Tag key={i}>{String(v)}</Tag>)}</Space>;
                    } else if (typeof value === 'object') {
                      display = (
                        <pre style={{ fontSize: 11, background: '#f9fafb', padding: 8, borderRadius: 6, margin: 0, maxHeight: 200, overflow: 'auto' }}>
                          {JSON.stringify(value, null, 2)}
                        </pre>
                      );
                    } else {
                      display = <Text>{String(value)}</Text>;
                    }
                    return <Descriptions.Item key={key} label={label}>{display}</Descriptions.Item>;
                  })}
                </Descriptions>
              </div>
            )}
          </div>
        )}
      </Drawer>
    </div>
  );
}

export default ResourceCatalogPage;
