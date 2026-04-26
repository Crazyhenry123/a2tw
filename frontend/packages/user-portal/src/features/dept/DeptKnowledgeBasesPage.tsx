import React, { useState } from 'react';
import { Table, Button, Modal, Form, Input, Select, Tag, Popconfirm, message, Spin } from 'antd';
import { PlusOutlined, EditOutlined, DeleteOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { apiClient } from '@a2tw/api-client';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';

import type { ColumnsType } from 'antd/es/table';

/* ---- types ---- */
interface KnowledgeBase {
  id: string;
  name: string;
  description: string;
  source_type: string;
  source_config: Record<string, any>;
  status: string;
  created_at: string;
}

interface KBForm {
  name: string;
  description: string;
  source_type: string;
  source_config: string; // JSON string in the textarea
}

/* ---- constants ---- */
const SOURCE_TYPES = [
  { value: 's3', label: 'S3 Bucket' },
  { value: 'manual', label: 'Manual Upload' },
  { value: 'bedrock_kb', label: 'Bedrock KB' },
  { value: 'url', label: 'URL / Web Crawl' },
];

const SOURCE_COLORS: Record<string, string> = {
  s3: 'orange',
  manual: 'blue',
  bedrock_kb: 'purple',
  url: 'cyan',
};

const STATUS_COLORS: Record<string, string> = {
  published: '#22C55E',
  active: '#22C55E',
  draft: '#F59E0B',
  creating: '#F59E0B',
  syncing: '#1B65F1',
  draining: '#EF4444',
  abandoned: '#EF4444',
  error: '#EF4444',
  inactive: '#9ca3af',
};

/* ---- component ---- */
function DeptKnowledgeBasesPage() {
  const [modalOpen, setModalOpen] = useState(false);
  const [editingKB, setEditingKB] = useState<KnowledgeBase | null>(null);
  const [form] = Form.useForm<KBForm>();
  const queryClient = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ['dept', 'knowledge-bases'],
    queryFn: () =>
      apiClient.get<KnowledgeBase[]>('/api/v1/dept/knowledge-bases').then((r) => r.data),
  });

  const createMutation = useMutation({
    mutationFn: (values: { name: string; description: string; source_type: string; source_config: Record<string, any> }) =>
      apiClient.post('/api/v1/dept/knowledge-bases', values).then((r) => r.data),
    onSuccess: () => {
      message.success('Knowledge base created');
      queryClient.invalidateQueries({ queryKey: ['dept', 'knowledge-bases'] });
      closeModal();
    },
    onError: () => message.error('Failed to create knowledge base'),
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, values }: { id: string; values: { name: string; description: string; source_type: string; source_config: Record<string, any> } }) =>
      apiClient.patch(`/api/v1/dept/knowledge-bases/${id}`, values).then((r) => r.data),
    onSuccess: () => {
      message.success('Knowledge base updated');
      queryClient.invalidateQueries({ queryKey: ['dept', 'knowledge-bases'] });
      closeModal();
    },
    onError: () => message.error('Failed to update knowledge base'),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) =>
      apiClient.delete(`/api/v1/dept/knowledge-bases/${id}`).then((r) => r.data),
    onSuccess: () => {
      message.success('Knowledge base deleted');
      queryClient.invalidateQueries({ queryKey: ['dept', 'knowledge-bases'] });
    },
    onError: () => message.error('Failed to delete knowledge base'),
  });

  const publishMutation = useMutation({
    mutationFn: (id: string) =>
      apiClient.patch(`/api/v1/dept/knowledge-bases/${id}`, { status: 'published' }).then((r) => r.data),
    onSuccess: () => {
      message.success('Knowledge base published — now available to department users');
      queryClient.invalidateQueries({ queryKey: ['dept', 'knowledge-bases'] });
    },
    onError: () => message.error('Failed to publish'),
  });

  const unpublishMutation = useMutation({
    mutationFn: (id: string) =>
      apiClient.patch(`/api/v1/dept/knowledge-bases/${id}`, { status: 'draft' }).then((r) => r.data),
    onSuccess: () => {
      message.success('Knowledge base unpublished');
      queryClient.invalidateQueries({ queryKey: ['dept', 'knowledge-bases'] });
    },
    onError: () => message.error('Failed to unpublish'),
  });

  const kbs: KnowledgeBase[] = Array.isArray(data) ? data : [];

  const closeModal = () => {
    setModalOpen(false);
    setEditingKB(null);
    form.resetFields();
  };

  const openCreate = () => {
    setEditingKB(null);
    form.resetFields();
    setModalOpen(true);
  };

  const openEdit = (record: KnowledgeBase) => {
    setEditingKB(record);
    form.setFieldsValue({
      name: record.name,
      description: record.description,
      source_type: record.source_type,
      source_config: JSON.stringify(record.source_config ?? {}, null, 2),
    });
    setModalOpen(true);
  };

  const handleSubmit = () => {
    form.validateFields().then((values) => {
      let parsedConfig: Record<string, any> = {};
      try {
        parsedConfig = values.source_config ? JSON.parse(values.source_config) : {};
      } catch {
        message.error('Invalid JSON in source configuration');
        return;
      }

      const payload = {
        name: values.name,
        description: values.description,
        source_type: values.source_type,
        source_config: parsedConfig,
      };

      if (editingKB) {
        updateMutation.mutate({ id: editingKB.id, values: payload });
      } else {
        createMutation.mutate(payload);
      }
    });
  };

  const columns: ColumnsType<KnowledgeBase> = [
    { title: 'Name', dataIndex: 'name', key: 'name', width: 200 },
    {
      title: 'Source',
      dataIndex: 'source_type',
      key: 'source_type',
      width: 130,
      render: (type: string) => (
        <Tag color={SOURCE_COLORS[type] ?? 'default'}>{type.replace('_', ' ')}</Tag>
      ),
    },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 110,
      render: (status: string) => {
        const color = STATUS_COLORS[status] ?? '#9ca3af';
        return (
          <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <span
              style={{
                width: 8,
                height: 8,
                borderRadius: '50%',
                background: color,
                display: 'inline-block',
              }}
            />
            {status}
          </span>
        );
      },
    },
    {
      title: 'Description',
      dataIndex: 'description',
      key: 'description',
      ellipsis: true,
    },
    {
      title: 'Created',
      dataIndex: 'created_at',
      key: 'created_at',
      width: 120,
      render: (v: string) => (v ? new Date(v).toLocaleDateString() : '-'),
    },
    {
      title: 'Actions',
      key: 'actions',
      width: 220,
      render: (_: unknown, record: KnowledgeBase) => (
        <span style={{ display: 'flex', gap: 4 }}>
          {record.status === 'draft' && (
            <Button type="link" size="small" style={{ color: '#22C55E' }}
              onClick={() => {
                publishMutation.mutate(record.id);
              }}>
              Publish
            </Button>
          )}
          {record.status === 'published' && (
            <Popconfirm title="Unpublish this KB?" onConfirm={() => unpublishMutation.mutate(record.id)}>
              <Button type="link" size="small" style={{ color: '#F59E0B' }}>Unpublish</Button>
            </Popconfirm>
          )}
          <Button type="link" size="small" icon={<EditOutlined />} onClick={() => openEdit(record)}>
            Edit
          </Button>
          <Popconfirm
            title="Delete this knowledge base?"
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
        <PageHeader title="Knowledge Bases" subtitle="Manage department knowledge bases" />
        <Spin size="large" style={{ display: 'block', margin: '64px auto' }} />
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="Knowledge Bases"
        subtitle="Manage department knowledge bases"
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            Create Knowledge Base
          </Button>
        }
      />

      <Table<KnowledgeBase>
        rowKey="id"
        size="small"
        columns={columns}
        dataSource={kbs}
        pagination={{ pageSize: 25, showTotal: (total) => `${total} knowledge bases`, size: 'small' }}
        style={{ background: '#fff' }}
      />

      {/* ---- create / edit modal ---- */}
      <Modal
        title={editingKB ? `Edit: ${editingKB.name}` : 'Create Knowledge Base'}
        open={modalOpen}
        onOk={handleSubmit}
        onCancel={closeModal}
        confirmLoading={createMutation.isPending || updateMutation.isPending}
        okText={editingKB ? 'Save' : 'Create'}
        width={560}
      >
        <Form<KBForm> form={form} layout="vertical" requiredMark={false}>
          <Form.Item
            name="name"
            label="Name"
            rules={[{ required: true, message: 'Enter a name' }]}
          >
            <Input placeholder="e.g. Product Documentation" />
          </Form.Item>

          <Form.Item name="description" label="Description">
            <Input.TextArea rows={2} placeholder="What this knowledge base contains" />
          </Form.Item>

          <Form.Item
            name="source_type"
            label="Source Type"
            rules={[{ required: true, message: 'Select a source type' }]}
          >
            <Select placeholder="Select source" options={SOURCE_TYPES} />
          </Form.Item>

          <Form.Item
            name="source_config"
            label="Source Configuration (JSON)"
            extra='e.g. {"bucket": "my-bucket", "prefix": "docs/"}'
          >
            <Input.TextArea
              rows={4}
              placeholder='{"bucket": "my-bucket", "prefix": "docs/"}'
              style={{ fontFamily: 'monospace', fontSize: 12 }}
            />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}

export default DeptKnowledgeBasesPage;
