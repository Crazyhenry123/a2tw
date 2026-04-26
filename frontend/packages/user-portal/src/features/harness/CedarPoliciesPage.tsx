import React, { useState } from 'react';
import {
  Alert, Button, Card, Drawer, Form, Input, Modal, Popconfirm, Select, Space, Table, Tabs, Tag, Typography, message,
} from 'antd';
import {
  PlusOutlined, DeleteOutlined, CheckCircleOutlined, StopOutlined,
  FileProtectOutlined, CodeOutlined, CloudUploadOutlined,
} from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import {
  useCedarPolicies, useCreateCedarPolicy, useDeleteCedarPolicy,
  useActivateCedarPolicy, useDeactivateCedarPolicy, useCompileCedarPolicy,
} from '@a2tw/api-client';
import { useAppStore } from '../../app/store';

const { TextArea } = Input;
const { Text, Paragraph } = Typography;

const ALL_SCOPE_LEVELS = [
  { value: 'organization', label: 'Organization' },
  { value: 'department', label: 'Department' },
  { value: 'workspace', label: 'Workspace' },
  { value: 'mob', label: 'MOB' },
  { value: 'agent', label: 'Agent' },
];

function getScopeOptions(roleLevel: number) {
  if (roleLevel === 0) return ALL_SCOPE_LEVELS;
  if (roleLevel === 1) return ALL_SCOPE_LEVELS.filter(s => s.value !== 'organization');
  return ALL_SCOPE_LEVELS.filter(s => ['workspace', 'mob', 'agent'].includes(s.value));
}

const STATUS_COLORS: Record<string, string> = {
  draft: 'default',
  active: 'success',
  inactive: 'warning',
};

export default function CedarPoliciesPage() {
  const user = useAppStore((s) => s.user);
  const isGlobalAdmin = (user?.role_level ?? 99) === 0;
  const isDeptAdmin = (user?.role_level ?? 99) === 1;
  const isAdmin = (user?.role_level ?? 99) <= 1;
  const canWrite = true; // All roles can write policies scoped to their own resources

  const [createOpen, setCreateOpen] = useState(false);
  const [compileOpen, setCompileOpen] = useState(false);
  const [detailId, setDetailId] = useState<string | null>(null);
  const [filterScope, setFilterScope] = useState<string | undefined>();
  const [filterStatus, setFilterStatus] = useState<string | undefined>();

  const { data: policies, isLoading } = useCedarPolicies({ scope_level: filterScope, status: filterStatus });
  const createMutation = useCreateCedarPolicy();
  const deleteMutation = useDeleteCedarPolicy();
  const activateMutation = useActivateCedarPolicy();
  const deactivateMutation = useDeactivateCedarPolicy();
  const compileMutation = useCompileCedarPolicy();

  const [createForm] = Form.useForm();
  const [compileForm] = Form.useForm();

  const handleCreate = async () => {
    try {
      const values = await createForm.validateFields();
      await createMutation.mutateAsync(values);
      message.success('Cedar policy created');
      setCreateOpen(false);
      createForm.resetFields();
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.message || 'Failed to create policy');
    }
  };

  const handleCompile = async () => {
    try {
      const values = await compileForm.validateFields();
      await compileMutation.mutateAsync(values);
      message.success('Policy compiled');
      setCompileOpen(false);
      compileForm.resetFields();
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.message || 'Failed to compile');
    }
  };

  const columns = [
    {
      title: 'Scope',
      dataIndex: 'scope_level',
      key: 'scope_level',
      width: 120,
      render: (v: string) => <Tag>{v}</Tag>,
    },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (v: string) => <Tag color={STATUS_COLORS[v] || 'default'}>{v}</Tag>,
    },
    {
      title: 'Deployment Status',
      key: 'deploy_status',
      width: 140,
      render: (_: unknown, record: any) => {
        if (record.agentcore_policy_id) {
          return <Tag color="green">Pushed</Tag>;
        }
        if (record.status === 'active') {
          return <Tag color="orange">Pending Deploy</Tag>;
        }
        return <Tag>Draft</Tag>;
      },
    },
    {
      title: 'Cedar Policy',
      dataIndex: 'cedar_text',
      key: 'cedar_text',
      ellipsis: true,
      render: (v: string) => (
        <Text code style={{ fontSize: 12 }}>
          {v?.substring(0, 80)}{v?.length > 80 ? '...' : ''}
        </Text>
      ),
    },
    {
      title: 'Version',
      dataIndex: 'version',
      key: 'version',
      width: 80,
      align: 'center' as const,
    },
    {
      title: 'Compiled',
      dataIndex: 'compiled_at',
      key: 'compiled_at',
      width: 160,
      render: (v: string) => v ? new Date(v).toLocaleString() : '-',
    },
    ...(canWrite ? [{
      title: 'Actions',
      key: 'actions',
      width: 180,
      render: (_: unknown, record: any) => (
        <Space size="small">
          {record.status === 'draft' || record.status === 'inactive' ? (
            <Button
              type="link" size="small" icon={<CheckCircleOutlined />}
              onClick={() => activateMutation.mutate(record.id, { onSuccess: () => message.success('Activated') })}
              loading={activateMutation.isPending}
            >
              Activate
            </Button>
          ) : (
            <Button
              type="link" size="small" icon={<StopOutlined />}
              onClick={() => deactivateMutation.mutate(record.id, { onSuccess: () => message.success('Deactivated') })}
              loading={deactivateMutation.isPending}
            >
              Deactivate
            </Button>
          )}
          <Popconfirm title="Delete this policy?" onConfirm={() => deleteMutation.mutate(record.id)}>
            <Button type="text" danger size="small" icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    }] : []),
  ];

  const policyList = Array.isArray(policies) ? policies : [];

  return (
    <>
      <PageHeader
        title="Cedar Policies"
        subtitle="Manage Cedar authorization policies for tool-call governance"
        breadcrumbs={[{ title: 'Harness' }, { title: 'Cedar Policies' }]}
        extra={canWrite ? (
          <Space>
            <Button icon={<CodeOutlined />} onClick={() => setCompileOpen(true)}>
              Compile
            </Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
              Create Policy
            </Button>
          </Space>
        ) : undefined}
      />

      <Alert
        type="info"
        showIcon
        message="Policies enforce on deployed AI systems"
        description="Cedar policies are pushed to the AgentCore Policy Engine during deployment. They control tool access, conditional rules, and content restrictions on live agent runtimes. Policies created here take effect when the workspace is deployed."
        style={{ marginBottom: 16 }}
      />

      <Card style={{ marginBottom: 16 }}>
        <Space>
          <Select
            placeholder="Scope level"
            allowClear
            value={filterScope}
            onChange={setFilterScope}
            options={getScopeOptions(user?.role_level ?? 99)}
            style={{ width: 160 }}
          />
          <Select
            placeholder="Status"
            allowClear
            value={filterStatus}
            onChange={setFilterStatus}
            options={[
              { value: 'draft', label: 'Draft' },
              { value: 'active', label: 'Active' },
              { value: 'inactive', label: 'Inactive' },
            ]}
            style={{ width: 120 }}
          />
        </Space>
      </Card>

      <Table
        columns={columns}
        dataSource={policyList}
        rowKey="id"
        loading={isLoading}
        size="small"
        pagination={{ pageSize: 20, showSizeChanger: true }}
        onRow={(record) => ({ onClick: () => setDetailId(record.id), style: { cursor: 'pointer' } })}
      />

      {/* Create Modal */}
      <Modal
        title="Create Cedar Policy"
        open={createOpen}
        onOk={handleCreate}
        onCancel={() => { setCreateOpen(false); createForm.resetFields(); }}
        confirmLoading={createMutation.isPending}
        width={640}
      >
        <Form form={createForm} layout="vertical">
          <Form.Item name="scope_level" label="Scope Level" rules={[{ required: true }]} initialValue={isGlobalAdmin ? 'organization' : isDeptAdmin ? 'department' : 'workspace'}>
            <Select options={getScopeOptions(user?.role_level ?? 99)} />
          </Form.Item>
          <Form.Item name="scope_id" label="Scope ID (optional)">
            <Input placeholder="UUID of the agent, MOB, workspace, etc." />
          </Form.Item>
          <Form.Item name="cedar_text" label="Cedar Policy Text" rules={[{ required: true }]}>
            <TextArea
              rows={8}
              placeholder={'forbid(principal, action == Action::"invoke_tool", resource)\nwhen { resource.toolName in ["delete_db"] };'}
              style={{ fontFamily: 'monospace', fontSize: 13 }}
            />
          </Form.Item>
        </Form>
      </Modal>

      {/* Compile Modal */}
      <Modal
        title="Compile Cedar Policy"
        open={compileOpen}
        onOk={handleCompile}
        onCancel={() => { setCompileOpen(false); compileForm.resetFields(); }}
        confirmLoading={compileMutation.isPending}
        width={560}
      >
        <Form form={compileForm} layout="vertical">
          <Tabs items={[
            {
              key: 'guardrail',
              label: 'From Guardrail',
              children: (
                <Form.Item name="guardrail_id" label="Guardrail ID">
                  <Input placeholder="UUID of existing guardrail" />
                </Form.Item>
              ),
            },
            {
              key: 'description',
              label: 'From Description',
              children: (
                <Form.Item name="description" label="Natural Language Description">
                  <TextArea rows={4} placeholder="Block all delete operations on production databases" />
                </Form.Item>
              ),
            },
          ]} />
        </Form>
      </Modal>

      {/* Detail Drawer */}
      <Drawer
        title="Policy Detail"
        open={!!detailId}
        onClose={() => setDetailId(null)}
        width={560}
      >
        {detailId && <PolicyDetail policyId={detailId} />}
      </Drawer>
    </>
  );
}

function PolicyDetail({ policyId }: { policyId: string }) {
  // Use the list hook and find by ID (single-policy hook not yet available)
  const { data: policy, isLoading } = useCedarPolicies();
  const found = Array.isArray(policy) ? policy.find((p: any) => p.id === policyId) : null;

  if (isLoading) return <div>Loading...</div>;
  if (!found) return <div>Policy not found</div>;

  return (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      <div>
        <Text type="secondary">ID</Text>
        <Paragraph copyable>{found.id}</Paragraph>
      </div>
      <div>
        <Text type="secondary">Scope</Text>
        <div><Tag>{found.scope_level}</Tag> {found.scope_id || ''}</div>
      </div>
      <div>
        <Text type="secondary">Status</Text>
        <div><Tag color={STATUS_COLORS[found.status]}>{found.status}</Tag></div>
      </div>
      <div>
        <Text type="secondary">Cedar Text</Text>
        <pre style={{
          background: '#f5f5f5', padding: 12, borderRadius: 6,
          fontSize: 13, fontFamily: 'monospace', whiteSpace: 'pre-wrap',
          maxHeight: 400, overflow: 'auto',
        }}>
          {found.cedar_text}
        </pre>
      </div>
      <div>
        <Text type="secondary">Version</Text>
        <div>{found.version}</div>
      </div>
      <div>
        <Text type="secondary">Compiled At</Text>
        <div>{found.compiled_at ? new Date(found.compiled_at).toLocaleString() : '-'}</div>
      </div>
    </Space>
  );
}
