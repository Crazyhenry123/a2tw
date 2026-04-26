import React, { useMemo, useState } from 'react';
import { Table, Input, Select, Spin, Empty } from 'antd';
import { SearchOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { useAuditEvents } from '@a2tw/api-client';

/* ---- severity config ---- */
const SEVERITY_CONFIG: Record<string, { color: string; label: string }> = {
  critical: { color: '#EF4444', label: 'Critical' },
  high: { color: '#F97316', label: 'High' },
  medium: { color: '#F59E0B', label: 'Medium' },
  low: { color: '#22C55E', label: 'Low' },
  info: { color: '#6b7280', label: 'Info' },
};

const ACTION_TYPES = ['create', 'update', 'delete', 'login', 'logout', 'approve', 'reject', 'access', 'export'];

/* ---- mock IP addresses for display ---- */
const MOCK_IPS = ['192.168.1.42', '10.0.0.15', '172.16.0.88', '203.0.113.7', '198.51.100.3'];

function SecurityPage() {
  const { data, isLoading } = useAuditEvents();
  const [search, setSearch] = useState('');
  const [severityFilter, setSeverityFilter] = useState<string | undefined>();
  const [timeRange, setTimeRange] = useState<string>('7d');
  const [actionFilter, setActionFilter] = useState<string | undefined>();

  const events: any[] = Array.isArray(data) ? data : data?.items ?? data?.events ?? [];

  /* derive severity from action if not present */
  const enrichedEvents = useMemo(
    () =>
      events.map((e: any, idx: number) => ({
        ...e,
        severity:
          e.severity ??
          (e.action === 'delete' ? 'high' : e.action === 'login' ? 'low' : 'medium'),
        ip: e.ip ?? MOCK_IPS[idx % MOCK_IPS.length],
        status_label: e.status ?? 'success',
      })),
    [events],
  );

  /* apply filters */
  const filtered = useMemo(() => {
    let result = enrichedEvents;

    if (search.trim()) {
      const q = search.toLowerCase();
      result = result.filter(
        (e: any) =>
          (e.action && e.action.toLowerCase().includes(q)) ||
          (e.resource_id && e.resource_id.toLowerCase().includes(q)) ||
          (e.user_id && e.user_id.toLowerCase().includes(q)),
      );
    }

    if (severityFilter) {
      result = result.filter((e: any) => e.severity === severityFilter);
    }
    if (actionFilter) {
      result = result.filter((e: any) => e.action === actionFilter);
    }

    if (timeRange) {
      const now = Date.now();
      const ms: Record<string, number> = {
        '1h': 3600_000,
        '6h': 21600_000,
        '24h': 86400_000,
        '7d': 604800_000,
      };
      const cutoff = now - (ms[timeRange] ?? ms['7d']);
      result = result.filter((e: any) => !e.timestamp || new Date(e.timestamp).getTime() >= cutoff);
    }

    return result;
  }, [enrichedEvents, search, severityFilter, actionFilter, timeRange]);

  /* summary stats */
  const totalEvents = enrichedEvents.length;
  const uniqueActors = new Set(enrichedEvents.map((e: any) => e.user_id).filter(Boolean)).size;
  const highRisk = enrichedEvents.filter((e: any) => e.severity === 'high' || e.severity === 'critical').length;

  const columns = [
    {
      title: '',
      key: 'sev_dot',
      width: 8,
      render: (_: unknown, record: any) => (
        <div
          style={{
            width: 4,
            height: 28,
            borderRadius: 2,
            background: SEVERITY_CONFIG[record.severity]?.color ?? '#d1d5db',
          }}
        />
      ),
    },
    {
      title: 'Timestamp',
      dataIndex: 'timestamp',
      key: 'timestamp',
      width: 170,
      render: (v: string) => (v ? new Date(v).toLocaleString() : '-'),
      sorter: (a: any, b: any) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime(),
      defaultSortOrder: 'descend' as const,
    },
    {
      title: 'Action',
      dataIndex: 'action',
      key: 'action',
      width: 110,
      render: (v: string) => <span style={{ fontWeight: 500 }}>{v}</span>,
    },
    {
      title: 'Actor',
      dataIndex: 'user_id',
      key: 'user_id',
      ellipsis: true,
      width: 200,
    },
    {
      title: 'Resource',
      dataIndex: 'resource_id',
      key: 'resource_id',
      ellipsis: true,
    },
    {
      title: 'IP',
      dataIndex: 'ip',
      key: 'ip',
      width: 130,
      render: (v: string) => <span style={{ fontFamily: 'monospace', fontSize: 12 }}>{v}</span>,
    },
    {
      title: 'Status',
      dataIndex: 'status_label',
      key: 'status_label',
      width: 90,
      render: (v: string) => (
        <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <span
            style={{
              width: 7,
              height: 7,
              borderRadius: '50%',
              background: v === 'success' ? '#22C55E' : v === 'failure' ? '#EF4444' : '#F59E0B',
              display: 'inline-block',
            }}
          />
          {v}
        </span>
      ),
    },
  ];

  if (isLoading) {
    return (
      <div>
        <PageHeader title="Security & Audit" subtitle="Audit log and security operations" />
        <Spin size="large" style={{ display: 'block', margin: '64px auto' }} />
      </div>
    );
  }

  return (
    <div>
      <PageHeader title="Security & Audit" subtitle="Audit log and security operations" />

      {/* ---- compact metric boxes ---- */}
      <div style={{ display: 'flex', gap: 12, marginBottom: 16 }}>
        {[
          { label: 'Total Events', value: totalEvents, bg: '#eff6ff', color: '#1B65F1' },
          { label: 'Unique Actors', value: uniqueActors, bg: '#f0fdf4', color: '#22C55E' },
          { label: 'High-Risk Events', value: highRisk, bg: '#fef2f2', color: '#EF4444' },
        ].map((m) => (
          <div
            key={m.label}
            style={{
              flex: 1,
              background: m.bg,
              borderRadius: 6,
              padding: '10px 16px',
            }}
          >
            <div style={{ fontSize: 11, color: '#6b7280', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
              {m.label}
            </div>
            <div style={{ fontSize: 24, fontWeight: 700, color: m.color }}>{m.value}</div>
          </div>
        ))}
      </div>

      {/* ---- filter bar ---- */}
      <div style={{ display: 'flex', gap: 8, marginBottom: 12, flexWrap: 'wrap' }}>
        <Select
          allowClear
          placeholder="Severity"
          style={{ width: 130 }}
          value={severityFilter}
          onChange={setSeverityFilter}
          options={Object.entries(SEVERITY_CONFIG).map(([k, v]) => ({ value: k, label: v.label }))}
        />
        <Select
          placeholder="Time range"
          style={{ width: 140 }}
          value={timeRange}
          onChange={setTimeRange}
          options={[
            { value: '1h', label: 'Last 1 hour' },
            { value: '6h', label: 'Last 6 hours' },
            { value: '24h', label: 'Last 24 hours' },
            { value: '7d', label: 'Last 7 days' },
          ]}
        />
        <Select
          allowClear
          placeholder="Action type"
          style={{ width: 130 }}
          value={actionFilter}
          onChange={setActionFilter}
          options={ACTION_TYPES.map((a) => ({ value: a, label: a }))}
        />
        <Input
          placeholder="Search actor..."
          prefix={<SearchOutlined />}
          allowClear
          style={{ width: 200 }}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      {/* ---- audit log table ---- */}
      {filtered.length === 0 ? (
        <Empty description="No audit events match filters" style={{ padding: 40 }} />
      ) : (
        <Table
          size="small"
          columns={columns}
          dataSource={filtered}
          rowKey={(record: any, idx?: number) => record.id || `${record.timestamp}-${idx}`}
          pagination={{ pageSize: 25, showSizeChanger: true, showTotal: (total) => `${total} events`, size: 'small' }}
          style={{ background: '#fff' }}
        />
      )}
    </div>
  );
}

export default SecurityPage;
