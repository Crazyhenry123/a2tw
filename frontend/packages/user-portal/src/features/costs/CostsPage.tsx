import React from 'react';
import { Card, Row, Col, Statistic, Table, Tag } from 'antd';
import { DollarOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { useCostSummary, useBudgets } from '@a2tw/api-client';

function CostsPage() {
  const { data: cost } = useCostSummary();
  const { data: budgets } = useBudgets();

  const modelData = cost?.by_model
    ? Object.entries(cost.by_model).map(([model, amount]) => ({ model, amount }))
    : [];

  return (
    <div>
      <PageHeader title="Cost Center" subtitle="Monitor your token consumption and budget status" />
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card><Statistic title="Period" value={cost?.period || '-'} /></Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card><Statistic title="Total Cost" value={cost?.total_cost_usd || 0} prefix="$" precision={2} /></Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card><Statistic title="Budget Status" value={cost?.budget_status || '-'} valueStyle={{ color: cost?.budget_status === 'within_budget' ? '#22C55E' : '#EF4444' }} /></Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card><Statistic title="Active Budgets" value={budgets?.length || 0} /></Card>
        </Col>
      </Row>

      <Card title="Cost by Model" style={{ marginTop: 16 }}>
        <Table
          dataSource={modelData}
          columns={[
            { title: 'Model', dataIndex: 'model', key: 'model' },
            { title: 'Cost', dataIndex: 'amount', key: 'amount', render: (v: number) => `$${v.toFixed(2)}` },
          ]}
          rowKey="model"
          pagination={false}
        />
      </Card>

      <Card title="Budgets" style={{ marginTop: 16 }}>
        <Table
          dataSource={budgets || []}
          columns={[
            { title: 'Scope', dataIndex: 'scope', key: 'scope' },
            { title: 'Monthly Limit', dataIndex: 'monthly_limit_usd', key: 'limit', render: (v: number) => `$${v.toFixed(2)}` },
            { title: 'Current Spend', dataIndex: 'current_spend', key: 'spend', render: (v: number) => `$${(v || 0).toFixed(2)}` },
            { title: 'Created', dataIndex: 'created_at', key: 'created', render: (v: string) => v ? new Date(v).toLocaleDateString() : '-' },
          ]}
          rowKey="id"
          pagination={false}
        />
      </Card>
    </div>
  );
}

export default CostsPage;
