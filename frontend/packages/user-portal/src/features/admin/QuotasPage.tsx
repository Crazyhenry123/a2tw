import React, { useState } from 'react';
import { Table, Card, Button, Modal, Form, Input, InputNumber, message, Spin } from 'antd';
import { PlusOutlined } from '@ant-design/icons';
import { useAdminQuotas, useCreateQuota } from '@a2tw/api-client';
import { PageHeader } from '@a2tw/design-system';

import type { ColumnsType } from 'antd/es/table';

interface QuotaRecord {
  id: string;
  name: string;
  max_workspaces: number;
  max_agents: number;
  max_mobs_per_workspace: number;
  max_deployed_systems: number;
  monthly_token_limit: number;
  storage_limit_bytes: number;
}

interface CreateQuotaForm {
  name: string;
  max_workspaces: number;
  max_agents: number;
  max_mobs_per_workspace: number;
  max_deployed_systems: number;
  monthly_token_limit: number;
  storage_limit_bytes: number;
}

function formatBytes(bytes: number): string {
  if (bytes === 0) return '0 B';
  if (bytes >= 1_073_741_824) {
    return `${(bytes / 1_073_741_824).toFixed(1)} GB`;
  }
  if (bytes >= 1_048_576) {
    return `${(bytes / 1_048_576).toFixed(1)} MB`;
  }
  return `${(bytes / 1_024).toFixed(1)} KB`;
}

function QuotasPage() {
  const [modalOpen, setModalOpen] = useState(false);
  const [form] = Form.useForm<CreateQuotaForm>();

  const { data: quotasData, isLoading } = useAdminQuotas();
  const createQuota = useCreateQuota();

  const handleCreate = () => {
    form.validateFields().then((values) => {
      createQuota.mutate(values, {
        onSuccess: () => {
          message.success('Quota template created successfully');
          setModalOpen(false);
          form.resetFields();
        },
        onError: () => {
          message.error('Failed to create quota template');
        },
      });
    });
  };

  const columns: ColumnsType<QuotaRecord> = [
    {
      title: 'Name',
      dataIndex: 'name',
      key: 'name',
    },
    {
      title: 'Max Workspaces',
      dataIndex: 'max_workspaces',
      key: 'max_workspaces',
      align: 'right',
      render: (v: number) => v.toLocaleString(),
    },
    {
      title: 'Max Agents',
      dataIndex: 'max_agents',
      key: 'max_agents',
      align: 'right',
      render: (v: number) => v.toLocaleString(),
    },
    {
      title: 'MOBs / Workspace',
      dataIndex: 'max_mobs_per_workspace',
      key: 'max_mobs_per_workspace',
      align: 'right',
      render: (v: number) => v.toLocaleString(),
    },
    {
      title: 'Max Deployed',
      dataIndex: 'max_deployed_systems',
      key: 'max_deployed_systems',
      align: 'right',
      render: (v: number) => v.toLocaleString(),
    },
    {
      title: 'Monthly Tokens',
      dataIndex: 'monthly_token_limit',
      key: 'monthly_token_limit',
      align: 'right',
      render: (v: number) => v.toLocaleString(),
    },
    {
      title: 'Storage Limit',
      dataIndex: 'storage_limit_bytes',
      key: 'storage_limit_bytes',
      align: 'right',
      render: (v: number) => formatBytes(v),
    },
  ];

  return (
    <div>
      <PageHeader
        title="Quota Management"
        subtitle="Define quota templates for users and departments"
        extra={
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => setModalOpen(true)}
          >
            Create Quota
          </Button>
        }
      />

      <Card>
        {isLoading ? (
          <div style={{ display: 'flex', justifyContent: 'center', padding: 40 }}>
            <Spin />
          </div>
        ) : (
          <Table<QuotaRecord>
            rowKey="id"
            columns={columns}
            dataSource={(quotasData ?? []) as QuotaRecord[]}
            pagination={false}
          />
        )}
      </Card>

      <Modal
        title="Create Quota Template"
        open={modalOpen}
        onOk={handleCreate}
        onCancel={() => {
          setModalOpen(false);
          form.resetFields();
        }}
        confirmLoading={createQuota.isPending}
        okText="Create"
        width={560}
      >
        <Form<CreateQuotaForm>
          form={form}
          layout="vertical"
          requiredMark={false}
        >
          <Form.Item
            name="name"
            label="Template Name"
            rules={[{ required: true, message: 'Please enter a template name' }]}
          >
            <Input placeholder="e.g. Enterprise Tier" />
          </Form.Item>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0 16px' }}>
            <Form.Item
              name="max_workspaces"
              label="Max Workspaces"
              rules={[{ required: true, message: 'Required' }]}
            >
              <InputNumber min={1} style={{ width: '100%' }} placeholder="e.g. 10" />
            </Form.Item>

            <Form.Item
              name="max_agents"
              label="Max Agents"
              rules={[{ required: true, message: 'Required' }]}
            >
              <InputNumber min={1} style={{ width: '100%' }} placeholder="e.g. 50" />
            </Form.Item>

            <Form.Item
              name="max_mobs_per_workspace"
              label="MOBs per Workspace"
              rules={[{ required: true, message: 'Required' }]}
            >
              <InputNumber min={1} style={{ width: '100%' }} placeholder="e.g. 5" />
            </Form.Item>

            <Form.Item
              name="max_deployed_systems"
              label="Max Deployed Systems"
              rules={[{ required: true, message: 'Required' }]}
            >
              <InputNumber min={1} style={{ width: '100%' }} placeholder="e.g. 20" />
            </Form.Item>

            <Form.Item
              name="monthly_token_limit"
              label="Monthly Token Limit"
              rules={[{ required: true, message: 'Required' }]}
            >
              <InputNumber min={0} style={{ width: '100%' }} placeholder="e.g. 1000000" />
            </Form.Item>

            <Form.Item
              name="storage_limit_bytes"
              label="Storage Limit (bytes)"
              rules={[{ required: true, message: 'Required' }]}
              extra="e.g. 10737418240 = 10 GB"
            >
              <InputNumber min={0} style={{ width: '100%' }} placeholder="e.g. 10737418240" />
            </Form.Item>
          </div>
        </Form>
      </Modal>
    </div>
  );
}

export default QuotasPage;
