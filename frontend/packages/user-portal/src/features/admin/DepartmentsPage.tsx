import React, { useState } from 'react';
import { Table, Button, Modal, Form, InputNumber, message, Spin, Popconfirm } from 'antd';
import { EditOutlined, DeleteOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { apiClient } from '@a2tw/api-client';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';

import type { ColumnsType } from 'antd/es/table';

/* ---- types ---- */
interface DepartmentRecord {
  id: string;
  name: string;
  user_count: number;
  max_agents: number;
  max_mobs: number;
  max_workspaces: number;
  max_deployed_systems: number;
  monthly_token_limit: number;
  max_knowledge_bases: number;
}

interface ThrottleForm {
  max_agents: number;
  max_mobs: number;
  max_workspaces: number;
  max_deployed_systems: number;
  monthly_token_limit: number;
  max_knowledge_bases: number;
}

/* ---- styles ---- */
const statBoxStyle: React.CSSProperties = {
  flex: 1,
  padding: '12px 20px',
  borderRight: '1px solid #f0f0f0',
  textAlign: 'center' as const,
};

const counterLabel: React.CSSProperties = {
  fontSize: 11,
  color: '#9ca3af',
  textTransform: 'uppercase' as const,
  letterSpacing: '0.05em',
};

/* ---- component ---- */
function DepartmentsPage() {
  const [editModal, setEditModal] = useState<DepartmentRecord | null>(null);
  const [form] = Form.useForm<ThrottleForm>();
  const queryClient = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ['admin', 'departments'],
    queryFn: () =>
      apiClient.get<DepartmentRecord[]>('/api/v1/admin/departments').then((r) => r.data),
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, values }: { id: string; values: ThrottleForm }) =>
      apiClient.put(`/api/v1/admin/departments/${id}/throttles`, values).then((r) => r.data),
    onSuccess: () => {
      message.success('Throttles updated');
      queryClient.invalidateQueries({ queryKey: ['admin', 'departments'] });
      setEditModal(null);
    },
    onError: () => message.error('Failed to update throttles'),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) =>
      apiClient.delete(`/api/v1/admin/departments/${id}`).then((r) => r.data),
    onSuccess: () => {
      message.success('Department removed');
      queryClient.invalidateQueries({ queryKey: ['admin', 'departments'] });
    },
    onError: () => message.error('Failed to delete department'),
  });

  const departments: DepartmentRecord[] = Array.isArray(data) ? data : [];

  const totalUsers = departments.reduce((sum, d) => sum + (d.user_count ?? 0), 0);
  const totalAgentsCap = departments.reduce((sum, d) => sum + (d.max_agents ?? 0), 0);

  const handleEditOpen = (record: DepartmentRecord) => {
    setEditModal(record);
    form.setFieldsValue({
      max_agents: record.max_agents,
      max_mobs: record.max_mobs,
      max_workspaces: record.max_workspaces,
      max_deployed_systems: record.max_deployed_systems,
      monthly_token_limit: record.monthly_token_limit,
      max_knowledge_bases: record.max_knowledge_bases,
    });
  };

  const handleEditSave = () => {
    if (!editModal) return;
    form.validateFields().then((values) => {
      updateMutation.mutate({ id: editModal.id, values });
    });
  };

  const columns: ColumnsType<DepartmentRecord> = [
    { title: 'Department', dataIndex: 'name', key: 'name', width: 180 },
    {
      title: 'Users',
      dataIndex: 'user_count',
      key: 'user_count',
      width: 80,
      align: 'right',
      render: (v: number) => v?.toLocaleString() ?? 0,
    },
    {
      title: 'Max Agents',
      dataIndex: 'max_agents',
      key: 'max_agents',
      width: 100,
      align: 'right',
      render: (v: number) => v?.toLocaleString() ?? '-',
    },
    {
      title: 'Max MOBs',
      dataIndex: 'max_mobs',
      key: 'max_mobs',
      width: 100,
      align: 'right',
      render: (v: number) => v?.toLocaleString() ?? '-',
    },
    {
      title: 'Max Workspaces',
      dataIndex: 'max_workspaces',
      key: 'max_workspaces',
      width: 120,
      align: 'right',
      render: (v: number) => v?.toLocaleString() ?? '-',
    },
    {
      title: 'Max Deployed',
      dataIndex: 'max_deployed_systems',
      key: 'max_deployed_systems',
      width: 110,
      align: 'right',
      render: (v: number) => v?.toLocaleString() ?? '-',
    },
    {
      title: 'Monthly Tokens',
      dataIndex: 'monthly_token_limit',
      key: 'monthly_token_limit',
      width: 120,
      align: 'right',
      render: (v: number) => v?.toLocaleString() ?? '-',
    },
    {
      title: 'Max KBs',
      dataIndex: 'max_knowledge_bases',
      key: 'max_knowledge_bases',
      width: 90,
      align: 'right',
      render: (v: number) => v?.toLocaleString() ?? '-',
    },
    {
      title: 'Actions',
      key: 'actions',
      width: 100,
      render: (_: unknown, record: DepartmentRecord) => (
        <span style={{ display: 'flex', gap: 8 }}>
          <Button
            type="link"
            size="small"
            icon={<EditOutlined />}
            onClick={() => handleEditOpen(record)}
          >
            Edit
          </Button>
          <Popconfirm
            title="Delete this department?"
            description="This will remove all throttle configuration for this department."
            onConfirm={() => deleteMutation.mutate(record.id)}
            okText="Delete"
            okButtonProps={{ danger: true }}
          >
            <Button type="link" size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </span>
      ),
    },
  ];

  if (isLoading) {
    return (
      <div>
        <PageHeader title="Department Throttles" subtitle="Manage resource limits per department" />
        <Spin size="large" style={{ display: 'block', margin: '64px auto' }} />
      </div>
    );
  }

  return (
    <div>
      <PageHeader title="Department Throttles" subtitle="Manage resource limits per department" />

      {/* ---- compact stats ---- */}
      <div
        style={{
          display: 'flex',
          background: '#fff',
          border: '1px solid #f0f0f0',
          borderRadius: 6,
          marginBottom: 16,
        }}
      >
        <div style={statBoxStyle}>
          <div style={counterLabel}>Departments</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#111827' }}>{departments.length}</div>
        </div>
        <div style={statBoxStyle}>
          <div style={counterLabel}>Total Users</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#1B65F1' }}>{totalUsers}</div>
        </div>
        <div style={{ ...statBoxStyle, borderRight: 'none' }}>
          <div style={counterLabel}>Agent Capacity</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#22C55E' }}>{totalAgentsCap}</div>
        </div>
      </div>

      {/* ---- table ---- */}
      <Table<DepartmentRecord>
        rowKey="id"
        size="small"
        columns={columns}
        dataSource={departments}
        pagination={{ pageSize: 25, showTotal: (total) => `${total} departments`, size: 'small' }}
        style={{ background: '#fff' }}
      />

      {/* ---- edit throttles modal ---- */}
      <Modal
        title={`Edit Throttles: ${editModal?.name ?? ''}`}
        open={!!editModal}
        onOk={handleEditSave}
        onCancel={() => setEditModal(null)}
        confirmLoading={updateMutation.isPending}
        okText="Save"
        width={520}
      >
        <Form<ThrottleForm> form={form} layout="vertical" requiredMark={false}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0 16px' }}>
            <Form.Item name="max_agents" label="Max Agents" rules={[{ required: true }]}>
              <InputNumber min={0} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item name="max_mobs" label="Max MOBs" rules={[{ required: true }]}>
              <InputNumber min={0} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item name="max_workspaces" label="Max Workspaces" rules={[{ required: true }]}>
              <InputNumber min={0} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item name="max_deployed_systems" label="Max Deployed Systems" rules={[{ required: true }]}>
              <InputNumber min={0} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item name="monthly_token_limit" label="Monthly Token Limit" rules={[{ required: true }]}>
              <InputNumber min={0} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item name="max_knowledge_bases" label="Max Knowledge Bases" rules={[{ required: true }]}>
              <InputNumber min={0} style={{ width: '100%' }} />
            </Form.Item>
          </div>
        </Form>
      </Modal>
    </div>
  );
}

export default DepartmentsPage;
