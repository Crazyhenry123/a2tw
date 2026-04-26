import React from 'react';
import { Card, Row, Col, Statistic, Table, Spin, Empty } from 'antd';
import { PageHeader } from '@a2tw/design-system';
import { useUsageAnalytics } from '@a2tw/api-client';
import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip } from 'recharts';

const COLORS = ['#1677FF', '#22C55E', '#F59E0B', '#EF4444', '#8B5CF6', '#06B6D4', '#EC4899', '#14B8A6'];

function UsagePage() {
  const { data, isLoading } = useUsageAnalytics();

  if (isLoading) {
    return (
      <div>
        <PageHeader title="Usage Analytics" subtitle="Platform usage metrics and department breakdown" />
        <Spin size="large" style={{ display: 'block', marginTop: 64 }} />
      </div>
    );
  }

  if (!data) {
    return (
      <div>
        <PageHeader title="Usage Analytics" subtitle="Platform usage metrics and department breakdown" />
        <Empty description="No usage data available" style={{ marginTop: 64 }} />
      </div>
    );
  }

  const departments = data.departments
    ? Object.entries(data.departments).map(([name, value]) => ({
        name,
        value: typeof value === 'number' ? value : (value as any)?.total ?? 0,
      }))
    : [];

  const departmentColumns = [
    { title: 'Department', dataIndex: 'name', key: 'name' },
    {
      title: 'Usage',
      dataIndex: 'value',
      key: 'value',
      render: (v: number) => v.toLocaleString(),
      sorter: (a: any, b: any) => a.value - b.value,
    },
    {
      title: 'Share',
      key: 'share',
      render: (_: any, record: any) => {
        const total = departments.reduce((sum, d) => sum + d.value, 0);
        return total > 0 ? `${((record.value / total) * 100).toFixed(1)}%` : '-';
      },
    },
  ];

  return (
    <div>
      <PageHeader title="Usage Analytics" subtitle="Platform usage metrics and department breakdown" />

      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic title="Total Requests" value={data.total_requests ?? data.total ?? 0} />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic title="Active Users" value={data.active_users ?? 0} />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic title="Total Tokens" value={data.total_tokens ?? 0} />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic title="Departments" value={departments.length} />
          </Card>
        </Col>
      </Row>

      {departments.length > 0 && (
        <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
          <Col xs={24} lg={12}>
            <Card title="Usage by Department">
              <ResponsiveContainer width="100%" height={320}>
                <PieChart>
                  <Pie
                    data={departments}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    outerRadius={120}
                    label={({ name, percent }) => `${name} (${(percent * 100).toFixed(0)}%)`}
                  >
                    {departments.map((_, idx) => (
                      <Cell key={idx} fill={COLORS[idx % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip formatter={(value: number) => value.toLocaleString()} />
                </PieChart>
              </ResponsiveContainer>
            </Card>
          </Col>
          <Col xs={24} lg={12}>
            <Card title="Department Breakdown">
              <Table
                columns={departmentColumns}
                dataSource={departments}
                rowKey="name"
                pagination={false}
                size="small"
              />
            </Card>
          </Col>
        </Row>
      )}
    </div>
  );
}

export default UsagePage;
