import React, { useMemo, useState } from 'react';
import { Card, Input, Select, Table, Tag, Space } from 'antd';
import { FileSearchOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { useAuditEvents } from '@a2tw/api-client';

function LogsPage() {
  const { data: response, isLoading } = useAuditEvents();
  const [search, setSearch] = useState('');
  const [actionFilter, setActionFilter] = useState<string | undefined>(undefined);

  const allItems = response?.items ?? [];

  const logData = useMemo(() => {
    let filtered = allItems;
    if (search) {
      const q = search.toLowerCase();
      filtered = filtered.filter(
        (e: any) =>
          e.action?.toLowerCase().includes(q) ||
          e.resource_id?.toLowerCase().includes(q) ||
          e.actor_email?.toLowerCase().includes(q),
      );
    }
    if (actionFilter) {
      filtered = filtered.filter((e: any) => e.action?.startsWith(actionFilter));
    }
    return filtered;
  }, [allItems, search, actionFilter]);

  // Derive unique action prefixes for the filter dropdown
  const actionOptions = useMemo(() => {
    const prefixes = new Set(allItems.map((e: any) => e.action?.split('.')[0]).filter(Boolean));
    return [...prefixes].sort().map((p) => ({ value: p, label: p }));
  }, [allItems]);

  const columns = [
    {
      title: 'Action',
      dataIndex: 'action',
      key: 'action',
      render: (v: string) => <Tag color="blue">{v}</Tag>,
    },
    {
      title: 'Resource',
      key: 'resource',
      render: (_: any, r: any) => (
        <span>
          {r.resource_type && <Tag style={{ fontSize: 11 }}>{r.resource_type}</Tag>}
          <code style={{ fontSize: 12 }}>{r.resource_id?.slice(0, 12)}</code>
        </span>
      ),
    },
    {
      title: 'User',
      dataIndex: 'actor_email',
      key: 'actor_email',
      render: (v: string) => v || '—',
    },
    {
      title: 'Timestamp',
      dataIndex: 'timestamp',
      key: 'timestamp',
      width: 180,
      render: (v: string) => (v ? new Date(v).toLocaleString() : '—'),
    },
  ];

  return (
    <div>
      <PageHeader title="Logs" subtitle="View your activity and audit events" />
      <Card>
        <Space style={{ marginBottom: 16 }}>
          <Input
            placeholder="Search logs..."
            prefix={<FileSearchOutlined />}
            style={{ width: 300 }}
            allowClear
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <Select
            placeholder="Action"
            style={{ width: 160 }}
            allowClear
            value={actionFilter}
            onChange={setActionFilter}
            options={actionOptions}
          />
        </Space>
        <Table
          columns={columns}
          dataSource={logData}
          loading={isLoading}
          rowKey="id"
          pagination={{ pageSize: 20, showTotal: (t) => `${t} events`, size: 'small' }}
          size="small"
        />
      </Card>
    </div>
  );
}

export default LogsPage;
