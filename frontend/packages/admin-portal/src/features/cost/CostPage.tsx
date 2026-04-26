import React, { useState } from 'react';
import { Card, Row, Col, Statistic, Table, Button, Modal, Form, Input, InputNumber, message } from 'antd';
import { PlusOutlined, DollarOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { useCostSummary, useBudgets, useCreateBudget } from '@a2tw/api-client';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts';

function CostPage() {
  const { data: cost, isLoading: costLoading } = useCostSummary();
  const { data: budgets, isLoading: budgetsLoading } = useBudgets();
  const createBudget = useCreateBudget();
  const [createOpen, setCreateOpen] = useState(false);
  const [form] = Form.useForm();

  const modelData = cost?.by_model
    ? Object.entries(cost.by_model).map(([model, amount]) => ({ model, amount }))
    : [];

  const totalBudget = budgets?.reduce((sum, b) => sum + b.monthly_limit_usd, 0) ?? 0;
  const totalSpend = budgets?.reduce((sum, b) => sum + (b.current_spend ?? 0), 0) ?? 0;

  const handleCreateBudget = async () => {
    const values = await form.validateFields();
    await createBudget.mutateAsync(values);
    message.success('Budget created');
    setCreateOpen(false);
    form.resetFields();
  };

  const budgetColumns = [
    { title: 'Scope', dataIndex: 'scope', key: 'scope' },
    {
      title: 'Monthly Limit',
      dataIndex: 'monthly_limit_usd',
      key: 'limit',
      render: (v: number) => `$${v.toFixed(2)}`,
    },
    {
      title: 'Current Spend',
      dataIndex: 'current_spend',
      key: 'spend',
      render: (v: number) => `$${(v || 0).toFixed(2)}`,
    },
    {
      title: 'Utilization',
      key: 'utilization',
      render: (_: any, record: any) => {
        const pct = record.monthly_limit_usd > 0
          ? ((record.current_spend || 0) / record.monthly_limit_usd) * 100
          : 0;
        return (
          <span style={{ color: pct > 90 ? '#EF4444' : pct > 70 ? '#F59E0B' : '#22C55E' }}>
            {pct.toFixed(1)}%
          </span>
        );
      },
    },
    {
      title: 'Created',
      dataIndex: 'created_at',
      key: 'created',
      render: (v: string) => (v ? new Date(v).toLocaleDateString() : '-'),
    },
  ];

  const modelColumns = [
    { title: 'Model', dataIndex: 'model', key: 'model' },
    {
      title: 'Cost',
      dataIndex: 'amount',
      key: 'amount',
      render: (v: number) => `$${v.toFixed(2)}`,
      sorter: (a: any, b: any) => a.amount - b.amount,
    },
    {
      title: 'Share',
      key: 'share',
      render: (_: any, record: any) => {
        const total = modelData.reduce((sum, m) => sum + m.amount, 0);
        return total > 0 ? `${((record.amount / total) * 100).toFixed(1)}%` : '-';
      },
    },
  ];

  return (
    <div>
      <PageHeader title="Cost Management" subtitle="Track spending, model costs, and budget utilization" />

      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="Period"
              value={cost?.period || '-'}
              loading={costLoading}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="Total Cost"
              value={cost?.total_cost_usd || 0}
              prefix={<DollarOutlined />}
              precision={2}
              loading={costLoading}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="Budget Status"
              value={cost?.budget_status || '-'}
              valueStyle={{
                color: cost?.budget_status === 'within_budget' ? '#22C55E' : '#EF4444',
              }}
              loading={costLoading}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="Budget Utilization"
              value={totalBudget > 0 ? (totalSpend / totalBudget) * 100 : 0}
              suffix="%"
              precision={1}
              loading={budgetsLoading}
            />
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} lg={12}>
          <Card title="Cost by Model">
            {modelData.length > 0 ? (
              <ResponsiveContainer width="100%" height={300}>
                <BarChart data={modelData}>
                  <XAxis dataKey="model" tick={{ fontSize: 12 }} />
                  <YAxis tick={{ fontSize: 12 }} />
                  <Tooltip formatter={(value: number) => `$${value.toFixed(2)}`} />
                  <Bar dataKey="amount" fill="#1677FF" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div style={{ textAlign: 'center', padding: 40, color: '#999' }}>No model cost data</div>
            )}
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title="Model Breakdown">
            <Table
              columns={modelColumns}
              dataSource={modelData}
              rowKey="model"
              loading={costLoading}
              pagination={false}
              size="small"
            />
          </Card>
        </Col>
      </Row>

      <Card
        title="Budgets"
        style={{ marginTop: 16 }}
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
            Create Budget
          </Button>
        }
      >
        <Table
          columns={budgetColumns}
          dataSource={budgets || []}
          rowKey="id"
          loading={budgetsLoading}
          pagination={{ pageSize: 10, showSizeChanger: true }}
        />
      </Card>

      <Modal
        title="Create Budget"
        open={createOpen}
        onOk={handleCreateBudget}
        onCancel={() => {
          setCreateOpen(false);
          form.resetFields();
        }}
        confirmLoading={createBudget.isPending}
      >
        <Form form={form} layout="vertical">
          <Form.Item
            name="scope"
            label="Scope"
            rules={[{ required: true, message: 'Please enter a scope' }]}
          >
            <Input placeholder="e.g., department:engineering, workspace:main" />
          </Form.Item>
          <Form.Item
            name="monthly_limit_usd"
            label="Monthly Limit (USD)"
            rules={[{ required: true, message: 'Please enter a monthly limit' }]}
          >
            <InputNumber min={0} step={100} precision={2} prefix="$" style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}

export default CostPage;
