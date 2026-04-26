import React, { useState, useMemo, useEffect } from 'react';
import {
  Table, Button, Modal, Form, Input, Select, Tag, Popconfirm, Space, message, Spin,
  Checkbox, Collapse, Badge, Typography, Drawer, Descriptions, Switch, Tooltip,
} from 'antd';
import {
  PlusOutlined, DeleteOutlined, ImportOutlined, CheckCircleFilled,
  AppstoreOutlined, SearchOutlined, InfoCircleOutlined, SaveOutlined,
} from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { apiClient } from '@a2tw/api-client';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import type { ColumnsType } from 'antd/es/table';
import type { CheckboxChangeEvent } from 'antd/es/checkbox';

const { Text } = Typography;

/* ---- types ---- */
interface CatalogResource {
  id: string;
  resource_type: string;
  resource_id: string;
  resource_name: string;
  description: string;
  category: string | null;
  status: string;
  authorized_by: string | null;
  created_at: string;
}

interface DeptSelection {
  id: string;
  catalog_id: string;
  resource_type: string;
  resource_id: string;
  resource_name: string;
  description: string;
  created_at: string;
}

interface InventoryItem {
  resource_type: string;
  resource_id: string;
  resource_name: string;
  description: string;
  category: string;
  skill_type?: string;
  source?: string;
  compatible_role_types?: string[];
  in_catalog: boolean;
}

interface DepartmentRecord { id: string; name: string; [key: string]: unknown; }

interface ResourceDetail {
  id: string; resource_type: string; resource_id: string; resource_name: string;
  description: string; category: string; status: string; created_at: string;
  detail: Record<string, any>;
}

/* ---- constants ---- */
const RESOURCE_TYPES = [
  { value: 'skill', label: 'Skill' },
  { value: 'mcp_server', label: 'MCP Server' },
  { value: 'tool', label: 'Tool' },
  { value: 'model', label: 'Model' },
  { value: 'knowledge_base', label: 'Knowledge Base' },
];

const TYPE_COLORS: Record<string, string> = {
  skill: 'blue', mcp_server: 'purple', tool: 'cyan', model: 'green', knowledge_base: 'orange',
};

const CATEGORY_COLORS: Record<string, string> = {
  development: 'blue', data: 'green', analysis: 'purple', devops: 'cyan',
  integration: 'orange', communication: 'magenta', support: 'red', security: 'volcano',
  ml: 'geekblue', visualization: 'lime', extraction: 'gold', retrieval: 'processing',
  utility: 'default', automation: 'cyan', storage: 'default', hr: 'pink',
  procurement: 'default', testing: 'blue', knowledge: 'orange',
  project_management: 'purple', foundation_model: 'green',
};

/* ---- component ---- */
function CatalogPage() {
  const [authorizeModalOpen, setAuthorizeModalOpen] = useState(false);
  const [importModalOpen, setImportModalOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState<string | undefined>();
  const [categoryFilter, setCategoryFilter] = useState<string | undefined>();
  const [selectedDept, setSelectedDept] = useState<string | undefined>();
  const [pendingChanges, setPendingChanges] = useState<Map<string, boolean>>(new Map());
  const [detailId, setDetailId] = useState<string | null>(null);
  const [importSelected, setImportSelected] = useState<Set<string>>(new Set());
  const [form] = Form.useForm();
  const queryClient = useQueryClient();

  /* ---- queries ---- */
  const { data: catalogData, isLoading } = useQuery({
    queryKey: ['admin', 'catalog'],
    queryFn: () => apiClient.get<CatalogResource[]>('/api/v1/admin/catalog').then((r) => r.data),
  });

  const { data: departmentsData } = useQuery({
    queryKey: ['admin', 'departments'],
    queryFn: () => apiClient.get<DepartmentRecord[]>('/api/v1/admin/departments').then((r) => r.data),
  });

  const { data: deptSelectionsData, isLoading: deptSelectionsLoading } = useQuery({
    queryKey: ['admin', 'dept-selections', selectedDept],
    queryFn: () => apiClient.get<DeptSelection[]>(`/api/v1/dept/resources`, { params: { department: selectedDept } }).then((r) => r.data),
    enabled: !!selectedDept,
  });

  const { data: detailData, isLoading: detailLoading } = useQuery({
    queryKey: ['admin', 'catalog-detail', detailId],
    queryFn: () => apiClient.get<ResourceDetail>(`/api/v1/dept/catalog/${detailId}`).then((r) => r.data),
    enabled: !!detailId,
  });

  const { data: inventoryData, isLoading: inventoryLoading } = useQuery({
    queryKey: ['admin', 'inventory'],
    queryFn: () => apiClient.get<InventoryItem[]>('/api/v1/admin/inventory').then((r) => r.data),
    enabled: importModalOpen,
  });

  const departments: DepartmentRecord[] = Array.isArray(departmentsData) ? departmentsData : [];
  const allResources: CatalogResource[] = useMemo(() => Array.isArray(catalogData) ? catalogData : [], [catalogData]);
  const deptSelections: DeptSelection[] = useMemo(() => Array.isArray(deptSelectionsData) ? deptSelectionsData : [], [deptSelectionsData]);
  const inventoryItems: InventoryItem[] = useMemo(() => Array.isArray(inventoryData) ? inventoryData : [], [inventoryData]);

  /* Build a set of resource_ids currently enabled for the selected dept */
  const enabledResourceIds = useMemo(() => {
    const set = new Set<string>();
    deptSelections.forEach((s) => set.add(`${s.resource_type}::${s.resource_id}`));
    return set;
  }, [deptSelections]);

  /* Map from resource key to selection id (for disabling) */
  const selectionIdMap = useMemo(() => {
    const map = new Map<string, string>();
    deptSelections.forEach((s) => map.set(`${s.resource_type}::${s.resource_id}`, s.id));
    return map;
  }, [deptSelections]);

  /* Reset pending changes when department changes */
  useEffect(() => { setPendingChanges(new Map()); }, [selectedDept]);

  /* Compute effective state: base (from server) + pending changes */
  const isEnabled = (r: CatalogResource): boolean => {
    const key = `${r.resource_type}::${r.resource_id}`;
    if (pendingChanges.has(key)) return pendingChanges.get(key)!;
    return enabledResourceIds.has(key);
  };

  const hasPendingChanges = pendingChanges.size > 0;

  /* ---- mutations ---- */
  const authorizeMutation = useMutation({
    mutationFn: (values: any) => apiClient.post('/api/v1/admin/catalog', values).then((r) => r.data),
    onSuccess: () => { message.success('Resource authorized'); queryClient.invalidateQueries({ queryKey: ['admin', 'catalog'] }); setAuthorizeModalOpen(false); form.resetFields(); },
    onError: () => message.error('Failed to authorize resource'),
  });

  const revokeMutation = useMutation({
    mutationFn: (id: string) => apiClient.delete(`/api/v1/admin/catalog/${id}`).then((r) => r.data),
    onSuccess: () => { message.success('Resource revoked'); queryClient.invalidateQueries({ queryKey: ['admin', 'catalog'] }); },
    onError: () => message.error('Failed to revoke resource'),
  });

  const enableMutation = useMutation({
    mutationFn: ({ department, resource_type, resource_id }: { department: string; resource_type: string; resource_id: string }) =>
      apiClient.post('/api/v1/admin/resources', { resource_type, resource_id }, { params: { department } }).then((r) => r.data),
  });

  const disableMutation = useMutation({
    mutationFn: (selectionId: string) => apiClient.delete(`/api/v1/dept/resources/${selectionId}`).then((r) => r.data),
  });

  const importMutation = useMutation({
    mutationFn: (items: any[]) => apiClient.post('/api/v1/admin/catalog/import', { items }).then((r) => r.data),
    onSuccess: (data) => {
      message.success(`Imported ${data.imported} resource(s)`);
      queryClient.invalidateQueries({ queryKey: ['admin', 'catalog'] });
      queryClient.invalidateQueries({ queryKey: ['admin', 'inventory'] });
      setImportModalOpen(false); setImportSelected(new Set());
    },
    onError: () => message.error('Failed to import'),
  });

  /* ---- save all pending changes ---- */
  const [saving, setSaving] = useState(false);

  const handleSave = async () => {
    if (!selectedDept || pendingChanges.size === 0) return;
    setSaving(true);
    let successCount = 0;
    let errorCount = 0;

    for (const [key, shouldEnable] of pendingChanges.entries()) {
      const [resource_type, resource_id] = key.split('::');
      try {
        if (shouldEnable) {
          await enableMutation.mutateAsync({ department: selectedDept, resource_type, resource_id });
        } else {
          const selId = selectionIdMap.get(key);
          if (selId) await disableMutation.mutateAsync(selId);
        }
        successCount++;
      } catch {
        errorCount++;
      }
    }

    setSaving(false);
    setPendingChanges(new Map());
    queryClient.invalidateQueries({ queryKey: ['admin', 'dept-selections', selectedDept] });

    if (errorCount === 0) {
      message.success(`Saved ${successCount} change(s) for ${selectedDept}`);
    } else {
      message.warning(`${successCount} saved, ${errorCount} failed`);
    }
  };

  const toggleResource = (r: CatalogResource) => {
    const key = `${r.resource_type}::${r.resource_id}`;
    const currentlyEnabled = enabledResourceIds.has(key);
    const pendingValue = pendingChanges.get(key);

    setPendingChanges((prev) => {
      const next = new Map(prev);
      if (pendingValue !== undefined) {
        // Toggle back to original state = remove pending change
        next.delete(key);
      } else {
        // Toggle to opposite of server state
        next.set(key, !currentlyEnabled);
      }
      return next;
    });
  };

  /* ---- derived data ---- */
  const categories = useMemo(() => {
    const cats = new Set<string>();
    allResources.forEach((r) => { if (r.category) cats.add(r.category); });
    return Array.from(cats).sort();
  }, [allResources]);

  const filtered = useMemo(() => {
    let items = allResources;
    if (typeFilter) items = items.filter((r) => r.resource_type === typeFilter);
    if (categoryFilter) items = items.filter((r) => r.category === categoryFilter);
    if (search.trim()) {
      const q = search.toLowerCase();
      items = items.filter((r) =>
        r.resource_name.toLowerCase().includes(q) ||
        (r.description || '').toLowerCase().includes(q) ||
        (r.category || '').toLowerCase().includes(q),
      );
    }
    return [...items].sort((a, b) => {
      const catA = a.category ?? ''; const catB = b.category ?? '';
      if (catA !== catB) return catA.localeCompare(catB);
      return a.resource_name.localeCompare(b.resource_name);
    });
  }, [allResources, typeFilter, categoryFilter, search]);

  const typeCounts = useMemo(() =>
    allResources.reduce<Record<string, number>>((acc, r) => { acc[r.resource_type] = (acc[r.resource_type] ?? 0) + 1; return acc; }, {}),
    [allResources],
  );

  const inventoryByCategory = useMemo(() => {
    const groups: Record<string, InventoryItem[]> = {};
    inventoryItems.forEach((item) => { const cat = item.category || 'general'; if (!groups[cat]) groups[cat] = []; groups[cat].push(item); });
    return groups;
  }, [inventoryItems]);

  /* ---- columns ---- */
  const columns: ColumnsType<CatalogResource> = [
    ...(selectedDept ? [{
      title: 'Enabled',
      key: 'enabled',
      width: 80,
      align: 'center' as const,
      render: (_: unknown, record: CatalogResource) => {
        const key = `${record.resource_type}::${record.resource_id}`;
        const changed = pendingChanges.has(key);
        return (
          <Tooltip title={changed ? 'Unsaved change' : undefined}>
            <Switch
              size="small"
              checked={isEnabled(record)}
              onChange={() => toggleResource(record)}
              style={changed ? { boxShadow: '0 0 0 2px #faad14' } : undefined}
            />
          </Tooltip>
        );
      },
    }] : []),
    {
      title: 'Type',
      dataIndex: 'resource_type',
      key: 'resource_type',
      width: 120,
      render: (type: string) => <Tag color={TYPE_COLORS[type] ?? 'default'}>{type.replace(/_/g, ' ')}</Tag>,
    },
    { title: 'Name', dataIndex: 'resource_name', key: 'resource_name', width: 200 },
    {
      title: 'Category',
      dataIndex: 'category',
      key: 'category',
      width: 140,
      render: (cat: string | null) => cat ? <Tag color={CATEGORY_COLORS[cat] ?? 'default'}>{cat.replace(/_/g, ' ')}</Tag> : <Text type="secondary">—</Text>,
    },
    { title: 'Description', dataIndex: 'description', key: 'description', ellipsis: true },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 90,
      render: (status: string) => (
        <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <span style={{ width: 8, height: 8, borderRadius: '50%', background: status === 'active' ? '#22C55E' : '#9ca3af', display: 'inline-block' }} />
          {status}
        </span>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 100,
      render: (_: unknown, record: CatalogResource) => (
        <Space size={4}>
          <Button type="text" size="small" icon={<InfoCircleOutlined />} onClick={() => setDetailId(record.id)} />
          <Popconfirm title="Revoke this resource?" description="Departments using it will lose access." onConfirm={() => revokeMutation.mutate(record.id)} okText="Revoke" okButtonProps={{ danger: true }}>
            <Button type="text" size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ];

  if (isLoading) {
    return (
      <div>
        <PageHeader title="Resource Catalog" subtitle="Authorize and manage global resources" />
        <Spin size="large" style={{ display: 'block', margin: '64px auto' }} />
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="Resource Catalog"
        subtitle="Authorize and manage global resources"
        extra={
          <Space>
            <Button icon={<ImportOutlined />} onClick={() => setImportModalOpen(true)}>Import from Inventory</Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setAuthorizeModalOpen(true)}>Authorize Resource</Button>
          </Space>
        }
      />

      {/* ── Department selector + filters ── */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
        <Select
          placeholder="Select department to manage"
          value={selectedDept}
          onChange={(v) => setSelectedDept(v)}
          style={{ width: 260 }}
          allowClear
          options={departments.map((d) => ({ value: d.name, label: d.name }))}
        />
        {selectedDept && (
          <Tag color="blue">
            {deptSelections.length} enabled for {selectedDept}
            {hasPendingChanges && <Badge dot style={{ marginLeft: 6 }} />}
          </Tag>
        )}
        <div style={{ flex: 1 }} />
        <Input
          placeholder="Search resources..."
          prefix={<SearchOutlined style={{ color: '#bfbfbf' }} />}
          allowClear value={search} onChange={(e) => setSearch(e.target.value)}
          style={{ width: 260 }}
        />
        <Select allowClear placeholder="Type" value={typeFilter} onChange={setTypeFilter} style={{ width: 140 }}
          options={RESOURCE_TYPES.map((t) => ({ value: t.value, label: `${t.label} (${typeCounts[t.value] ?? 0})` }))}
        />
        <Select allowClear placeholder="Category" value={categoryFilter} onChange={setCategoryFilter} style={{ width: 160 }}
          options={categories.map((c) => ({ value: c, label: c.replace(/_/g, ' ') }))}
          suffixIcon={<AppstoreOutlined />}
        />
      </div>

      {/* ── Save bar ── */}
      {hasPendingChanges && selectedDept && (
        <div style={{
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          padding: '10px 16px', background: '#fffbe6', border: '1px solid #ffe58f',
          borderRadius: 8, marginBottom: 12,
        }}>
          <Text><Badge count={pendingChanges.size} style={{ backgroundColor: '#faad14' }} /> unsaved change(s) for <strong>{selectedDept}</strong></Text>
          <Space>
            <Button size="small" onClick={() => setPendingChanges(new Map())}>Discard</Button>
            <Button size="small" type="primary" icon={<SaveOutlined />} loading={saving} onClick={handleSave}>
              Save Changes
            </Button>
          </Space>
        </div>
      )}

      {/* ── Table ── */}
      <Table<CatalogResource>
        rowKey="id"
        size="small"
        columns={columns}
        dataSource={filtered}
        loading={deptSelectionsLoading}
        pagination={{ pageSize: 50, showTotal: (total) => `${total} resources`, showSizeChanger: true, size: 'small' }}
        style={{ background: '#fff' }}
      />

      {/* ── Detail Drawer ── */}
      <Drawer title={detailData?.resource_name ?? 'Resource Detail'} open={!!detailId} onClose={() => setDetailId(null)} width={500}>
        {detailLoading ? <Spin style={{ display: 'block', margin: '40px auto' }} /> : detailData ? (
          <div>
            <Descriptions column={1} size="small" bordered style={{ marginBottom: 20 }}>
              <Descriptions.Item label="Type"><Tag color={TYPE_COLORS[detailData.resource_type] ?? 'default'}>{detailData.resource_type.replace(/_/g, ' ')}</Tag></Descriptions.Item>
              <Descriptions.Item label="Name">{detailData.resource_name}</Descriptions.Item>
              <Descriptions.Item label="Description">{detailData.description || '—'}</Descriptions.Item>
              <Descriptions.Item label="Category">{detailData.category || '—'}</Descriptions.Item>
              <Descriptions.Item label="Status"><Tag color={detailData.status === 'active' ? 'green' : 'default'}>{detailData.status}</Tag></Descriptions.Item>
              <Descriptions.Item label="Resource ID"><Text copyable style={{ fontSize: 12 }}>{detailData.resource_id}</Text></Descriptions.Item>
              <Descriptions.Item label="Added">{detailData.created_at ? new Date(detailData.created_at).toLocaleDateString() : '—'}</Descriptions.Item>
            </Descriptions>
            {detailData.detail && Object.keys(detailData.detail).length > 0 && (
              <div>
                <Text strong style={{ fontSize: 13, textTransform: 'uppercase', color: '#6b7280' }}>Extended Details</Text>
                <Descriptions column={1} size="small" bordered style={{ marginTop: 8 }}>
                  {Object.entries(detailData.detail).map(([key, value]) => {
                    if (value === null || value === undefined) return null;
                    const label = key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
                    let display: React.ReactNode;
                    if (Array.isArray(value)) display = <Space wrap>{value.map((v, i) => <Tag key={i}>{String(v)}</Tag>)}</Space>;
                    else if (typeof value === 'object') display = <pre style={{ fontSize: 11, background: '#f9fafb', padding: 8, borderRadius: 6, margin: 0, maxHeight: 200, overflow: 'auto' }}>{JSON.stringify(value, null, 2)}</pre>;
                    else display = <Text>{String(value)}</Text>;
                    return <Descriptions.Item key={key} label={label}>{display}</Descriptions.Item>;
                  })}
                </Descriptions>
              </div>
            )}
          </div>
        ) : null}
      </Drawer>

      {/* ── Authorize Modal ── */}
      <Modal title="Authorize Resource" open={authorizeModalOpen} onOk={() => form.validateFields().then((v) => authorizeMutation.mutate(v))}
        onCancel={() => { setAuthorizeModalOpen(false); form.resetFields(); }} confirmLoading={authorizeMutation.isPending} okText="Authorize" width={520}>
        <Form form={form} layout="vertical" requiredMark={false}>
          <Form.Item name="resource_type" label="Type" rules={[{ required: true }]}>
            <Select placeholder="Select type" options={RESOURCE_TYPES} />
          </Form.Item>
          <Form.Item name="resource_name" label="Name" rules={[{ required: true }]}>
            <Input placeholder="e.g. Web Search Tool" />
          </Form.Item>
          <Form.Item name="resource_id" label="Resource ID" rules={[{ required: true }]}>
            <Input placeholder="e.g. web-search or ARN" />
          </Form.Item>
          <Form.Item name="description" label="Description"><Input.TextArea rows={2} /></Form.Item>
          <Form.Item name="category" label="Category"><Input placeholder="e.g. analysis, data, devops" /></Form.Item>
        </Form>
      </Modal>

      {/* ── Import Modal ── */}
      <Modal title="Import from Inventory" open={importModalOpen}
        onCancel={() => { setImportModalOpen(false); setImportSelected(new Set()); }} width={720}
        footer={[
          <Button key="cancel" onClick={() => { setImportModalOpen(false); setImportSelected(new Set()); }}>Cancel</Button>,
          <Button key="import" type="primary" icon={<ImportOutlined />} disabled={importSelected.size === 0}
            loading={importMutation.isPending}
            onClick={() => {
              const items = inventoryItems.filter((i) => importSelected.has(i.resource_id)).map((i) => ({
                resource_type: i.resource_type, resource_id: i.resource_id,
                resource_name: i.resource_name, description: i.description, category: i.category,
              }));
              if (items.length) importMutation.mutate(items); else message.warning('No items selected');
            }}>
            Import ({importSelected.size})
          </Button>,
        ]}>
        {inventoryLoading ? <Spin style={{ display: 'block', margin: '32px auto' }} /> :
          inventoryItems.length === 0 ? <Text type="secondary" style={{ display: 'block', textAlign: 'center', padding: 32 }}>No inventory items found.</Text> : (
          <div style={{ maxHeight: 480, overflowY: 'auto' }}>
            <Collapse defaultActiveKey={Object.keys(inventoryByCategory)}
              items={Object.entries(inventoryByCategory).sort(([a], [b]) => a.localeCompare(b)).map(([category, items]) => {
                const importable = items.filter((i) => !i.in_catalog);
                const selectedCount = importable.filter((i) => importSelected.has(i.resource_id)).length;
                const allSelected = importable.length > 0 && selectedCount === importable.length;
                return {
                  key: category,
                  label: (
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', paddingRight: 8 }}>
                      <Space><Tag color={CATEGORY_COLORS[category] ?? 'default'}>{category}</Tag><Text type="secondary">{items.length} items</Text></Space>
                      {importable.length > 0 && (
                        <Checkbox indeterminate={selectedCount > 0 && !allSelected} checked={allSelected}
                          onClick={(e) => e.stopPropagation()}
                          onChange={(e: CheckboxChangeEvent) => {
                            setImportSelected((prev) => {
                              const next = new Set(prev);
                              importable.forEach((i) => { if (e.target.checked) next.add(i.resource_id); else next.delete(i.resource_id); });
                              return next;
                            });
                          }}>Select all</Checkbox>
                      )}
                    </div>
                  ),
                  children: (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                      {items.map((item) => (
                        <div key={item.resource_id} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 4px', opacity: item.in_catalog ? 0.5 : 1 }}>
                          {item.in_catalog ? <CheckCircleFilled style={{ color: '#22C55E', fontSize: 16 }} /> :
                            <Checkbox checked={importSelected.has(item.resource_id)} onChange={(e: CheckboxChangeEvent) => {
                              setImportSelected((prev) => { const next = new Set(prev); if (e.target.checked) next.add(item.resource_id); else next.delete(item.resource_id); return next; });
                            }} />}
                          <Tag color={TYPE_COLORS[item.resource_type] ?? 'default'} style={{ margin: 0 }}>{item.resource_type.replace(/_/g, ' ')}</Tag>
                          <div style={{ flex: 1, minWidth: 0 }}>
                            <Text strong style={{ fontSize: 13 }}>{item.resource_name}</Text>
                            {item.description && <div style={{ fontSize: 12, color: '#9ca3af', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{item.description}</div>}
                          </div>
                          {item.in_catalog && <Tag color="green">In Catalog</Tag>}
                        </div>
                      ))}
                    </div>
                  ),
                };
              })} />
          </div>
        )}
      </Modal>
    </div>
  );
}

export default CatalogPage;
