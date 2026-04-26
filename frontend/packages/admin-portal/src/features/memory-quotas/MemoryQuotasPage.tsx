import React, { useState } from 'react';
import { Card, Table, Button, Modal, Form, Input, InputNumber, Popconfirm, Space, message } from 'antd';
import { PlusOutlined, EditOutlined, DeleteOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { apiClient } from '@a2tw/api-client';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';

interface DepartmentQuota {
  department: string;
  global_memory_limit_bytes: number;
  workspace_memory_limit_bytes: number;
  updated_at: string;
}

function formatMB(bytes: number): string {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function MemoryQuotasPage() {
  const queryClient = useQueryClient();
  const [modalOpen, setModalOpen] = useState(false);
  const [editingDept, setEditingDept] = useState<string | null>(null);
  const [form] = Form.useForm();

  const { data: quotas, isLoading } = useQuery({
    queryKey: ['admin', 'memory-quotas'],
    queryFn: async () => {
      try {
        const r = await apiClient.get('/api/v1/memory/admin/quotas');
        const data = r.data;
        // Backend returns {quotas: [...]} or flat array
        return (data?.quotas ?? data ?? []) as DepartmentQuota[];
      } catch {
        return [] as DepartmentQuota[];
      }
    },
  });

  const setQuotaMutation = useMutation({
    mutationFn: ({
      department,
      global_memory_limit_bytes,
      workspace_memory_limit_bytes,
    }: {
      department: string;
      global_memory_limit_bytes: number;
      workspace_memory_limit_bytes: number;
    }) =>
      apiClient
        .put(`/api/v1/memory/admin/quotas/${department}`, {
          global_memory_limit_bytes,
          workspace_memory_limit_bytes,
        })
        .then((r) => r.data),
    onSuccess: () => {
      message.success(editingDept ? 'Quota updated' : 'Quota created');
      queryClient.invalidateQueries({ queryKey: ['admin', 'memory-quotas'] });
      closeModal();
    },
    onError: () => message.error('Failed to save quota'),
  });

  const deleteQuotaMutation = useMutation({
    mutationFn: (department: string) =>
      apiClient.delete(`/api/v1/memory/admin/quotas/${department}`).then((r) => r.data),
    onSuccess: () => {
      message.success('Quota deleted');
      queryClient.invalidateQueries({ queryKey: ['admin', 'memory-quotas'] });
    },
    onError: () => message.error('Failed to delete quota'),
  });

  const closeModal = () => {
    setModalOpen(false);
    setEditingDept(null);
    form.resetFields();
  };

  const openCreate = () => {
    setEditingDept(null);
    form.resetFields();
    setModalOpen(true);
  };

  const openEdit = (record: DepartmentQuota) => {
    setEditingDept(record.department);
    form.setFieldsValue({
      department: record.department,
      global_limit_mb: record.global_memory_limit_bytes / (1024 * 1024),
      workspace_limit_mb: record.workspace_memory_limit_bytes / (1024 * 1024),
    });
    setModalOpen(true);
  };

  const handleSubmit = async () => {
    const values = await form.validateFields();
    setQuotaMutation.mutate({
      department: values.department,
      global_memory_limit_bytes: Math.round(values.global_limit_mb * 1024 * 1024),
      workspace_memory_limit_bytes: Math.round(values.workspace_limit_mb * 1024 * 1024),
    });
  };

  const columns = [
    { title: 'Department', dataIndex: 'department', key: 'department' },
    {
      title: 'Global Memory Limit',
      dataIndex: 'global_memory_limit_bytes',
      key: 'global_limit',
      render: (v: number) => formatMB(v),
      sorter: (a: DepartmentQuota, b: DepartmentQuota) =>
        a.global_memory_limit_bytes - b.global_memory_limit_bytes,
    },
    {
      title: 'Workspace Memory Limit',
      dataIndex: 'workspace_memory_limit_bytes',
      key: 'workspace_limit',
      render: (v: number) => formatMB(v),
      sorter: (a: DepartmentQuota, b: DepartmentQuota) =>
        a.workspace_memory_limit_bytes - b.workspace_memory_limit_bytes,
    },
    {
      title: 'Updated',
      dataIndex: 'updated_at',
      key: 'updated_at',
      render: (v: string) => (v ? new Date(v).toLocaleString() : '-'),
    },
    {
      title: 'Actions',
      key: 'actions',
      render: (_: any, record: DepartmentQuota) => (
        <Space>
          <Button
            type="text"
            size="small"
            icon={<EditOutlined />}
            onClick={() => openEdit(record)}
          />
          <Popconfirm
            title={`Delete quota for "${record.department}"?`}
            onConfirm={() => deleteQuotaMutation.mutate(record.department)}
            okText="Delete"
            okButtonProps={{ danger: true }}
          >
            <Button type="text" danger size="small" icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <PageHeader
        title="Memory Quotas"
        subtitle="Manage department-level memory storage quotas"
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            Set Quota
          </Button>
        }
      />

      <Card>
        <Table
          columns={columns}
          dataSource={quotas || []}
          rowKey="department"
          loading={isLoading}
          pagination={{ pageSize: 20, showSizeChanger: true }}
        />
      </Card>

      <Modal
        title={editingDept ? `Edit Quota: ${editingDept}` : 'Set Department Quota'}
        open={modalOpen}
        onOk={handleSubmit}
        onCancel={closeModal}
        confirmLoading={setQuotaMutation.isPending}
      >
        <Form form={form} layout="vertical">
          <Form.Item
            name="department"
            label="Department"
            rules={[{ required: true, message: 'Please enter a department name' }]}
          >
            <Input placeholder="e.g., engineering" disabled={!!editingDept} />
          </Form.Item>
          <Form.Item
            name="global_limit_mb"
            label="Global Memory Limit (MB)"
            rules={[{ required: true, message: 'Please enter a global memory limit' }]}
          >
            <InputNumber min={1} step={10} precision={0} style={{ width: '100%' }} addonAfter="MB" />
          </Form.Item>
          <Form.Item
            name="workspace_limit_mb"
            label="Workspace Memory Limit (MB)"
            rules={[{ required: true, message: 'Please enter a workspace memory limit' }]}
          >
            <InputNumber min={1} step={10} precision={0} style={{ width: '100%' }} addonAfter="MB" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}

export default MemoryQuotasPage;
