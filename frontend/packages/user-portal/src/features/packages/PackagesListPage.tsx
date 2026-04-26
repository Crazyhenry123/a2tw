import React from 'react';
import { useParams, Link } from 'react-router-dom';
import { Card, Spin, Table, Tag, Typography, Button, Space } from 'antd';
import { FolderOpenOutlined, RocketOutlined } from '@ant-design/icons';
import { usePackageList, type PackageSummary } from '@a2tw/api-client';
import { PageHeader } from '@a2tw/design-system';

const { Text } = Typography;

function statusColor(status: string): string {
  if (status === 'built') return 'blue';
  if (status === 'signed') return 'purple';
  if (status === 'deployed') return 'green';
  return 'default';
}

export default function PackagesListPage() {
  const { wid: workspaceId } = useParams<{ wid: string }>();
  const { data, isLoading } = usePackageList(workspaceId);

  if (isLoading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', padding: 64 }}>
        <Spin size="large" />
      </div>
    );
  }

  const packages = data ?? [];

  return (
    <div>
      <PageHeader
        title="Packages"
        subtitle="Deployment packages built from this workspace"
        breadcrumbs={[
          { title: 'Workspaces', href: '/workspaces' },
          {
            title: workspaceId?.slice(0, 8) ?? '',
            href: workspaceId ? `/workspaces/${workspaceId}` : undefined,
          },
          { title: 'Packages' },
        ]}
      />
      <Card>
        <Table<PackageSummary>
          rowKey="pkg_id"
          size="small"
          dataSource={packages}
          pagination={{ pageSize: 20 }}
          columns={[
            {
              title: 'Package',
              dataIndex: 'pkg_id',
              render: (pkgId) => <Text code>{pkgId.slice(0, 12)}…</Text>,
            },
            {
              title: 'Proposal',
              dataIndex: 'proposal_id',
              render: (pid) => <Text code style={{ fontSize: 11 }}>{pid.slice(0, 8)}</Text>,
            },
            {
              title: 'Status',
              dataIndex: 'status',
              render: (s) => <Tag color={statusColor(s)}>{s}</Tag>,
            },
            {
              title: 'Built',
              dataIndex: 'built_at',
              render: (d) => (d ? new Date(d).toLocaleString() : '—'),
            },
            {
              title: 'Signed',
              dataIndex: 'signed_at',
              render: (d) => (d ? new Date(d).toLocaleString() : '—'),
            },
            {
              title: 'Actions',
              render: (_, row) => (
                <Space size={6}>
                  {row.status === 'built' && (
                    <Link to={`/workspaces/${workspaceId}/packages/${row.pkg_id}`}>
                      <Button size="small" icon={<FolderOpenOutlined />}>Review</Button>
                    </Link>
                  )}
                  {row.status === 'signed' && (
                    <Link to={`/workspaces/${workspaceId}/packages/${row.pkg_id}`}>
                      <Button size="small" type="primary" icon={<RocketOutlined />}>Deploy</Button>
                    </Link>
                  )}
                  {row.status === 'deployed' && row.deployment_id && (
                    <Link to={`/deployments/${row.deployment_id}`}>
                      <Button size="small">View Deployment</Button>
                    </Link>
                  )}
                </Space>
              ),
            },
          ]}
        />
      </Card>
    </div>
  );
}
