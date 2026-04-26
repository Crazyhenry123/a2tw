import React, { useMemo, useState, useCallback, useRef } from 'react';
import { Tag, Tabs, Empty, Spin, Drawer, Descriptions, message } from 'antd';
import { InfoCircleOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { apiClient } from '@a2tw/api-client';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';

/* ---- types ---- */
interface CatalogResource {
  id: string;
  resource_type: string;
  resource_id: string;
  resource_name: string;
  description: string;
  category?: string;
  status: string;
}

interface DeptResource {
  id: string;
  catalog_id: string;
  resource_type: string;
  resource_id: string;
  resource_name: string;
  description: string;
  enabled_at: string;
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

type DragPayload =
  | { side: 'available'; resource_type: string; resource_id: string; catalog_id: string }
  | { side: 'enabled'; dept_resource_id: string };

/* ---- constants ---- */
const TYPE_COLORS: Record<string, string> = {
  skill: 'blue',
  mcp_server: 'purple',
  tool: 'cyan',
  model: 'green',
  knowledge_base: 'orange',
};

const RESOURCE_TYPES = ['skill', 'mcp_server', 'tool', 'model', 'knowledge_base'];
const DRAG_MIME = 'application/x-a2tw-resource';

/* ---- component ---- */
function DeptResourcesPage() {
  const [activeType, setActiveType] = useState('all');
  const [dropTarget, setDropTarget] = useState<'available' | 'enabled' | null>(null);
  const [detailId, setDetailId] = useState<string | null>(null);
  const dragPayloadRef = useRef<DragPayload | null>(null);
  const queryClient = useQueryClient();

  /* ---- data fetching ---- */
  const { data: catalogData, isLoading: catalogLoading } = useQuery({
    queryKey: ['dept', 'catalog'],
    queryFn: () => apiClient.get<CatalogResource[]>('/api/v1/dept/catalog').then((r) => r.data),
  });

  const { data: deptData, isLoading: deptLoading } = useQuery({
    queryKey: ['dept', 'resources'],
    queryFn: () => apiClient.get<DeptResource[]>('/api/v1/dept/resources').then((r) => r.data),
  });

  const { data: detailData, isLoading: detailLoading } = useQuery({
    queryKey: ['dept', 'catalog', detailId],
    queryFn: () => apiClient.get<ResourceDetail>(`/api/v1/dept/catalog/${detailId}`).then((r) => r.data),
    enabled: !!detailId,
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['dept', 'resources'] });
    queryClient.invalidateQueries({ queryKey: ['dept', 'catalog'] });
  };

  const enableMutation = useMutation({
    mutationFn: (resource: { resource_type: string; resource_id: string }) =>
      apiClient.post('/api/v1/dept/resources', resource).then((r) => r.data),
    onSuccess: () => { message.success('Resource enabled'); invalidate(); },
    onError: () => message.error('Failed to enable resource'),
  });

  const disableMutation = useMutation({
    mutationFn: (deptResourceId: string) =>
      apiClient.delete(`/api/v1/dept/resources/${deptResourceId}`).then((r) => r.data),
    onSuccess: () => { message.success('Resource disabled'); invalidate(); },
    onError: () => message.error('Failed to disable resource'),
  });

  const isLoading = catalogLoading || deptLoading;
  const catalogResources: CatalogResource[] = Array.isArray(catalogData) ? catalogData : [];
  const deptResources: DeptResource[] = Array.isArray(deptData) ? deptData : [];

  const enabledCatalogIds = useMemo(
    () => new Set(deptResources.map((r) => r.catalog_id)),
    [deptResources],
  );

  const available = useMemo(
    () => catalogResources.filter((r) => !enabledCatalogIds.has(r.id)),
    [catalogResources, enabledCatalogIds],
  );

  const filterByType = <T extends { resource_type: string }>(items: T[]) =>
    activeType === 'all' ? items : items.filter((r) => r.resource_type === activeType);

  const filteredAvailable = filterByType(available);
  const filteredEnabled = filterByType(deptResources);

  /* ---- drag handlers ---- */
  const onDragStart = useCallback((e: React.DragEvent, payload: DragPayload) => {
    dragPayloadRef.current = payload;
    e.dataTransfer.setData(DRAG_MIME, JSON.stringify(payload));
    e.dataTransfer.effectAllowed = 'move';
    // slight delay so the browser captures the ghost before we style
    requestAnimationFrame(() => {
      const el = e.currentTarget as HTMLElement;
      el.style.opacity = '0.4';
    });
  }, []);

  const onDragEnd = useCallback((e: React.DragEvent) => {
    (e.currentTarget as HTMLElement).style.opacity = '1';
    dragPayloadRef.current = null;
    setDropTarget(null);
  }, []);

  const onDragOver = useCallback((e: React.DragEvent, side: 'available' | 'enabled') => {
    const payload = dragPayloadRef.current;
    if (!payload) return;
    // only allow dropping on the opposite side
    if (payload.side === side) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    setDropTarget(side);
  }, []);

  const onDragLeave = useCallback((e: React.DragEvent, side: 'available' | 'enabled') => {
    // only clear if we actually left the panel (not entering a child)
    const related = e.relatedTarget as Node | null;
    if (related && (e.currentTarget as HTMLElement).contains(related)) return;
    if (dropTarget === side) setDropTarget(null);
  }, [dropTarget]);

  const onDrop = useCallback((e: React.DragEvent, side: 'available' | 'enabled') => {
    e.preventDefault();
    setDropTarget(null);
    const raw = e.dataTransfer.getData(DRAG_MIME);
    if (!raw) return;
    const payload: DragPayload = JSON.parse(raw);
    if (payload.side === side) return; // no-op same side

    if (side === 'enabled' && payload.side === 'available') {
      enableMutation.mutate({ resource_type: payload.resource_type, resource_id: payload.resource_id });
    } else if (side === 'available' && payload.side === 'enabled') {
      disableMutation.mutate(payload.dept_resource_id);
    }
  }, [enableMutation, disableMutation]);

  /* ---- group helper ---- */
  const groupByType = <T extends { resource_type: string }>(items: T[]) => {
    const groups: Record<string, T[]> = {};
    items.forEach((item) => {
      if (!groups[item.resource_type]) groups[item.resource_type] = [];
      groups[item.resource_type].push(item);
    });
    return groups;
  };

  if (isLoading) {
    return (
      <div>
        <PageHeader title="Department Resources" subtitle="Drag resources between panels to enable or disable" />
        <Spin size="large" style={{ display: 'block', margin: '64px auto' }} />
      </div>
    );
  }

  /* ---- render a single resource card ---- */
  const renderCard = (
    item: { id: string; resource_type: string; resource_id: string; resource_name: string; description: string; catalog_id?: string },
    side: 'available' | 'enabled',
  ) => {
    const payload: DragPayload =
      side === 'available'
        ? { side: 'available', resource_type: item.resource_type, resource_id: item.resource_id, catalog_id: item.id }
        : { side: 'enabled', dept_resource_id: item.id };

    // For enabled items, resolve catalog_id for the detail lookup
    const catalogId = side === 'available' ? item.id : (item as any).catalog_id ?? item.id;

    return (
      <div
        key={item.id}
        draggable
        onDragStart={(e) => onDragStart(e, payload)}
        onDragEnd={onDragEnd}
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          padding: '10px 12px',
          background: '#fafafa',
          borderRadius: 6,
          marginBottom: 6,
          cursor: 'grab',
          border: '1px solid transparent',
          transition: 'box-shadow 0.15s, border-color 0.15s',
        }}
        onMouseEnter={(e) => {
          (e.currentTarget as HTMLElement).style.borderColor = '#d1d5db';
          (e.currentTarget as HTMLElement).style.boxShadow = '0 1px 4px rgba(0,0,0,0.06)';
        }}
        onMouseLeave={(e) => {
          (e.currentTarget as HTMLElement).style.borderColor = 'transparent';
          (e.currentTarget as HTMLElement).style.boxShadow = 'none';
        }}
      >
        <div style={{ color: '#9ca3af', fontSize: 16, cursor: 'grab', flexShrink: 0 }}>⠿</div>
        <div
          style={{ flex: 1, minWidth: 0, cursor: 'pointer' }}
          onClick={() => setDetailId(catalogId)}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
            <Tag color={TYPE_COLORS[item.resource_type] ?? 'default'} style={{ margin: 0, flexShrink: 0 }}>
              {item.resource_type.replace('_', ' ')}
            </Tag>
            <span
              style={{
                fontWeight: 500,
                fontSize: 13,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
                minWidth: 0,
              }}
            >
              {item.resource_name}
            </span>
          </div>
          {item.description && (
            <div style={{ fontSize: 12, color: '#9ca3af', marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {item.description}
            </div>
          )}
        </div>
        <InfoCircleOutlined
          style={{ color: '#9ca3af', fontSize: 14, cursor: 'pointer', flexShrink: 0 }}
          onClick={(e) => { e.stopPropagation(); setDetailId(catalogId); }}
        />
      </div>
    );
  };

  /* ---- render grouped list ---- */
  const renderList = (
    items: Array<{ id: string; resource_type: string; resource_id: string; resource_name: string; description: string; catalog_id?: string }>,
    side: 'available' | 'enabled',
  ) => {
    const grouped = groupByType(items);
    const typeKeys = Object.keys(grouped).sort();

    if (typeKeys.length === 0) {
      return (
        <Empty
          description={side === 'available' ? 'All resources enabled' : 'No resources enabled yet — drag items here'}
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          style={{ padding: 40 }}
        />
      );
    }

    return typeKeys.map((type) => (
      <div key={type} style={{ marginBottom: 16 }}>
        <div style={{ fontSize: 11, fontWeight: 600, color: '#9ca3af', textTransform: 'uppercase', marginBottom: 6 }}>
          {type.replace('_', ' ')} ({grouped[type].length})
        </div>
        {grouped[type].map((item) => renderCard(item, side))}
      </div>
    ));
  };

  /* ---- drop zone panel ---- */
  const panelBase: React.CSSProperties = {
    background: '#fff',
    border: '2px solid #f0f0f0',
    borderRadius: 8,
    padding: 16,
    minHeight: 400,
    minWidth: 0,
    overflow: 'hidden',
    transition: 'border-color 0.2s, background 0.2s',
  };

  const panelHighlight: React.CSSProperties = {
    borderColor: '#1B65F1',
    background: '#f0f5ff',
  };

  const panelTitle: React.CSSProperties = {
    fontSize: 13,
    fontWeight: 600,
    color: '#6b7280',
    textTransform: 'uppercase',
    letterSpacing: '0.04em',
    marginBottom: 12,
  };

  return (
    <div>
      <PageHeader title="Department Resources" subtitle="Drag resources between panels to enable or disable" />

      <Tabs
        activeKey={activeType}
        onChange={setActiveType}
        items={[
          { key: 'all', label: 'All' },
          ...RESOURCE_TYPES.map((t) => ({ key: t, label: t.replace('_', ' ') })),
        ]}
        style={{ marginBottom: 12 }}
      />

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)', gap: 16 }}>
        {/* ---- Available panel ---- */}
        <div
          style={{ ...panelBase, ...(dropTarget === 'available' ? panelHighlight : {}) }}
          onDragOver={(e) => onDragOver(e, 'available')}
          onDragLeave={(e) => onDragLeave(e, 'available')}
          onDrop={(e) => onDrop(e, 'available')}
        >
          <div style={panelTitle}>Available ({filteredAvailable.length})</div>
          <div style={{ maxHeight: 520, overflowY: 'auto' }}>
            {renderList(filteredAvailable, 'available')}
          </div>
        </div>

        {/* ---- Enabled panel ---- */}
        <div
          style={{ ...panelBase, ...(dropTarget === 'enabled' ? panelHighlight : {}) }}
          onDragOver={(e) => onDragOver(e, 'enabled')}
          onDragLeave={(e) => onDragLeave(e, 'enabled')}
          onDrop={(e) => onDrop(e, 'enabled')}
        >
          <div style={panelTitle}>Enabled ({filteredEnabled.length})</div>
          <div style={{ maxHeight: 520, overflowY: 'auto' }}>
            {renderList(filteredEnabled, 'enabled')}
          </div>
        </div>
      </div>

      {/* ---- Resource Detail Drawer ---- */}
      <Drawer
        title={detailData?.resource_name ?? 'Resource Detail'}
        open={!!detailId}
        onClose={() => setDetailId(null)}
        width={480}
      >
        {detailLoading ? (
          <Spin style={{ display: 'block', margin: '40px auto' }} />
        ) : detailData ? (
          <div>
            <Descriptions column={1} size="small" style={{ marginBottom: 20 }}>
              <Descriptions.Item label="Type">
                <Tag color={TYPE_COLORS[detailData.resource_type] ?? 'default'}>
                  {detailData.resource_type.replace('_', ' ')}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label="Name">{detailData.resource_name}</Descriptions.Item>
              <Descriptions.Item label="Description">{detailData.description || '—'}</Descriptions.Item>
              <Descriptions.Item label="Category">{detailData.category || '—'}</Descriptions.Item>
              <Descriptions.Item label="Status">
                <Tag color={detailData.status === 'active' ? 'green' : 'default'}>{detailData.status}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="Resource ID">
                <code style={{ fontSize: 12 }}>{detailData.resource_id}</code>
              </Descriptions.Item>
              <Descriptions.Item label="Catalog ID">
                <code style={{ fontSize: 12 }}>{detailData.id}</code>
              </Descriptions.Item>
              <Descriptions.Item label="Added">{detailData.created_at ? new Date(detailData.created_at).toLocaleDateString() : '—'}</Descriptions.Item>
            </Descriptions>

            {/* Skill-specific detail */}
            {detailData.resource_type === 'skill' && detailData.detail && Object.keys(detailData.detail).length > 0 && (
              <div>
                <div style={{ fontSize: 13, fontWeight: 600, color: '#6b7280', textTransform: 'uppercase', marginBottom: 8 }}>Skill Details</div>
                <Descriptions column={1} size="small">
                  {detailData.detail.skill_type && <Descriptions.Item label="Type">{detailData.detail.skill_type}</Descriptions.Item>}
                  {detailData.detail.skill_source && <Descriptions.Item label="Source">{detailData.detail.skill_source}</Descriptions.Item>}
                  {detailData.detail.skill_status && (
                    <Descriptions.Item label="Skill Status">
                      <Tag color={detailData.detail.skill_status === 'approved' || detailData.detail.skill_status === 'published' ? 'green' : 'default'}>
                        {detailData.detail.skill_status}
                      </Tag>
                    </Descriptions.Item>
                  )}
                  {detailData.detail.skill_category && <Descriptions.Item label="Category">{detailData.detail.skill_category}</Descriptions.Item>}
                  {detailData.detail.compatible_role_types?.length > 0 && (
                    <Descriptions.Item label="Compatible Roles">
                      {detailData.detail.compatible_role_types.map((r: string) => <Tag key={r} style={{ marginBottom: 2 }}>{r}</Tag>)}
                    </Descriptions.Item>
                  )}
                  {detailData.detail.current_version_id && <Descriptions.Item label="Version">{detailData.detail.current_version_id.slice(0, 8)}…</Descriptions.Item>}
                </Descriptions>
                {detailData.detail.input_schema && (
                  <div style={{ marginTop: 12 }}>
                    <div style={{ fontSize: 12, fontWeight: 600, color: '#6b7280', marginBottom: 4 }}>Input Schema</div>
                    <pre style={{ fontSize: 11, background: '#f9fafb', padding: 10, borderRadius: 6, overflow: 'auto', maxHeight: 200 }}>
                      {JSON.stringify(detailData.detail.input_schema, null, 2)}
                    </pre>
                  </div>
                )}
                {detailData.detail.output_schema && (
                  <div style={{ marginTop: 12 }}>
                    <div style={{ fontSize: 12, fontWeight: 600, color: '#6b7280', marginBottom: 4 }}>Output Schema</div>
                    <pre style={{ fontSize: 11, background: '#f9fafb', padding: 10, borderRadius: 6, overflow: 'auto', maxHeight: 200 }}>
                      {JSON.stringify(detailData.detail.output_schema, null, 2)}
                    </pre>
                  </div>
                )}
              </div>
            )}

            {/* MCP Server detail */}
            {detailData.resource_type === 'mcp_server' && detailData.detail?.server_id && (
              <div>
                <div style={{ fontSize: 13, fontWeight: 600, color: '#6b7280', textTransform: 'uppercase', marginBottom: 8 }}>MCP Server Details</div>
                <Descriptions column={1} size="small">
                  <Descriptions.Item label="Server ID"><code>{detailData.detail.server_id}</code></Descriptions.Item>
                </Descriptions>
              </div>
            )}

            {/* Model detail */}
            {detailData.resource_type === 'model' && detailData.detail?.model_id && (
              <div>
                <div style={{ fontSize: 13, fontWeight: 600, color: '#6b7280', textTransform: 'uppercase', marginBottom: 8 }}>Model Details</div>
                <Descriptions column={1} size="small">
                  <Descriptions.Item label="Model ID"><code>{detailData.detail.model_id}</code></Descriptions.Item>
                </Descriptions>
              </div>
            )}
          </div>
        ) : (
          <Empty description="Resource not found" />
        )}
      </Drawer>
    </div>
  );
}

export default DeptResourcesPage;
