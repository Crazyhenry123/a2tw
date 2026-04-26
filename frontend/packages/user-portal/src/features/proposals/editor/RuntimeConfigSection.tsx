import React, { useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Divider,
  Form,
  Input,
  InputNumber,
  Modal,
  Radio,
  Row,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from 'antd';
import { DeleteOutlined, PlusOutlined, SafetyCertificateOutlined } from '@ant-design/icons';
import type { RuntimeConfigV2, ScanFinding } from '@a2tw/api-client';
import {
  useWorkspaceRuntimeRoles,
  useRegisterRuntimeRole,
  useCreateScopedTemplateRole,
} from '@a2tw/api-client';

const { Text } = Typography;

type RoleMode = 'default' | 'pick' | 'create';

interface Props {
  runtime: RuntimeConfigV2;
  onChange: (next: RuntimeConfigV2) => void;
  findings?: ScanFinding[];
  registerField?: (path: string, el: HTMLElement | null) => void;
  workspaceId?: string;
}

export function RuntimeConfigSection({
  runtime,
  onChange,
  findings = [],
  registerField,
  workspaceId,
}: Props) {
  const byPath = (sub: string) =>
    findings.filter((f) => f.path.replace(/^\$\.?/, '') === `runtime_config.${sub}`);
  const statusFor = (sub: string): 'error' | 'warning' | undefined => {
    const fs = byPath(sub);
    if (fs.some((f) => f.severity === 'critical')) return 'error';
    if (fs.some((f) => f.severity === 'warn')) return 'warning';
    return undefined;
  };
  const helpFor = (sub: string) => {
    const fs = byPath(sub);
    if (fs.length === 0) return undefined;
    return (
      <span style={{ color: fs.some((f) => f.severity === 'critical') ? '#cf1322' : '#d48806' }}>
        {fs.map((f) => f.message).join(' • ')}
      </span>
    );
  };

  const envEntries = Object.entries(runtime.environment_variables || {});

  const setEnv = (entries: Array<[string, string]>) => {
    const next: Record<string, string> = {};
    for (const [k, v] of entries) {
      if (k) next[k] = v;
    }
    onChange({ ...runtime, environment_variables: next });
  };

  // ── Runtime role selector state ────────────────────────────────────
  const { data: rolesData, isLoading: rolesLoading } = useWorkspaceRuntimeRoles(workspaceId);
  const registerRole = useRegisterRuntimeRole();
  const createScoped = useCreateScopedTemplateRole();
  const availableRoles = rolesData?.items ?? [];
  const currentArn = runtime.runtime_role_arn ?? '';
  const initialMode: RoleMode = currentArn ? 'pick' : 'default';
  const [roleMode, setRoleMode] = useState<RoleMode>(initialMode);
  const [registerModalOpen, setRegisterModalOpen] = useState(false);
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [byoArn, setByoArn] = useState('');
  const [byoName, setByoName] = useState('');
  const [scopedName, setScopedName] = useState('');

  const setRuntimeRoleArn = (arn: string | null) =>
    onChange({ ...runtime, runtime_role_arn: arn });

  const handleRegister = async () => {
    if (!workspaceId) return;
    try {
      const role = await registerRole.mutateAsync({
        workspace_id: workspaceId,
        arn: byoArn.trim(),
        name: byoName.trim() || byoArn.split('/').pop() || 'byo-role',
      });
      setRuntimeRoleArn(role.arn);
      setRoleMode('pick');
      setRegisterModalOpen(false);
      setByoArn('');
      setByoName('');
      message.success('Role registered');
    } catch (e: any) {
      message.error(e?.response?.data?.detail || 'Failed to register role');
    }
  };

  const handleCreateScoped = async () => {
    if (!workspaceId) return;
    try {
      const role = await createScoped.mutateAsync({
        workspace_id: workspaceId,
        name: scopedName.trim() || 'default',
      });
      setRuntimeRoleArn(role.arn);
      setRoleMode('pick');
      setCreateModalOpen(false);
      setScopedName('');
      message.success(`Created role ${role.arn}`);
    } catch (e: any) {
      message.error(e?.response?.data?.detail || 'Failed to create role');
    }
  };

  return (
    <Card size="small" title="Runtime config">
      <div ref={(el) => registerField?.('runtime_config', el)} data-runtime-path="runtime_config">
        <Row gutter={12}>
          <Col span={12}>
            <Form.Item
              label="Timeout (seconds)"
              validateStatus={statusFor('timeout_seconds')}
              help={helpFor('timeout_seconds')}
            >
              <InputNumber
                min={1}
                max={3600}
                value={runtime.timeout_seconds}
                onChange={(v) => onChange({ ...runtime, timeout_seconds: v ?? 300 })}
                style={{ width: '100%' }}
                data-testid="rt-timeout"
              />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item
              label="Max concurrent sessions"
              validateStatus={statusFor('max_concurrent_sessions')}
              help={helpFor('max_concurrent_sessions')}
            >
              <InputNumber
                min={1}
                max={1000}
                value={runtime.max_concurrent_sessions}
                onChange={(v) => onChange({ ...runtime, max_concurrent_sessions: v ?? 10 })}
                style={{ width: '100%' }}
                data-testid="rt-max-sessions"
              />
            </Form.Item>
          </Col>
        </Row>

        <Form.Item
          label="Network mode"
          validateStatus={statusFor('network_mode')}
          help={helpFor('network_mode')}
        >
          <Radio.Group
            value={runtime.network_mode}
            onChange={(e) => onChange({ ...runtime, network_mode: e.target.value })}
            data-testid="rt-network"
          >
            <Radio.Button value="PUBLIC">PUBLIC</Radio.Button>
            <Radio.Button value="VPC">VPC</Radio.Button>
          </Radio.Group>
        </Form.Item>

        <Divider style={{ margin: '12px 0' }} />

        <Form.Item
          label={<Space><SafetyCertificateOutlined />Runtime IAM role</Space>}
          validateStatus={statusFor('runtime_role_arn')}
          help={helpFor('runtime_role_arn')}
        >
          <Radio.Group
            value={roleMode}
            onChange={(e) => {
              const next = e.target.value as RoleMode;
              setRoleMode(next);
              if (next === 'default') setRuntimeRoleArn(null);
              if (next === 'pick' && !currentArn && availableRoles[0])
                setRuntimeRoleArn(availableRoles[0].arn);
            }}
            data-testid="rt-role-mode"
            style={{ marginBottom: 8 }}
          >
            <Radio.Button value="default">Default (workspace-scoped)</Radio.Button>
            <Radio.Button value="pick" disabled={availableRoles.length === 0}>
              Pick registered role
            </Radio.Button>
            <Radio.Button value="create">Register / Create new…</Radio.Button>
          </Radio.Group>

          {roleMode === 'default' && (
            <Alert
              type="info"
              showIcon
              message="Platform default role"
              description="The system will run under the shared a2tw-<env>-agentcore role, scoped to this workspace via session tags. No extra setup required."
            />
          )}

          {roleMode === 'pick' && (
            <Select
              style={{ width: '100%' }}
              placeholder={rolesLoading ? 'Loading registered roles…' : 'Select a role'}
              value={currentArn || undefined}
              onChange={(v) => setRuntimeRoleArn(v || null)}
              data-testid="rt-role-pick"
              options={availableRoles.map((r) => ({
                value: r.arn,
                label: (
                  <Space>
                    <Tag color={r.source === 'scoped_template' ? 'blue' : 'default'}>
                      {r.source}
                    </Tag>
                    <span>{r.name}</span>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {r.arn}
                    </Text>
                  </Space>
                ),
              }))}
              notFoundContent={
                <div style={{ padding: 8 }}>
                  <Text type="secondary">
                    No roles registered yet. Use “Register / Create new…”.
                  </Text>
                </div>
              }
            />
          )}

          {roleMode === 'create' && (
            <Space wrap>
              <Button onClick={() => setRegisterModalOpen(true)} data-testid="rt-role-byo">
                Register existing ARN (BYO)
              </Button>
              <Button
                type="primary"
                onClick={() => setCreateModalOpen(true)}
                data-testid="rt-role-scoped"
              >
                Create scoped-template role
              </Button>
            </Space>
          )}
        </Form.Item>

        <Divider style={{ margin: '12px 0' }} />

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
          <Text strong>Environment variables</Text>
          <Button
            size="small"
            icon={<PlusOutlined />}
            onClick={() => setEnv([...envEntries, ['', '']])}
            data-testid="rt-env-add"
          >
            Add
          </Button>
        </div>
        {envEntries.length === 0 ? (
          <Text type="secondary">No environment variables.</Text>
        ) : (
          <Table
            size="small"
            pagination={false}
            rowKey={(_r, i) => `env-${i ?? 0}`}
            dataSource={envEntries.map(([k, v], i) => ({ key: i, k, v }))}
            columns={[
              {
                title: 'Key',
                dataIndex: 'k',
                render: (_: unknown, __: unknown, i: number) => (
                  <Input
                    value={envEntries[i][0]}
                    onChange={(e) => {
                      const next = envEntries.map((p, j) => (j === i ? ([e.target.value, p[1]] as [string, string]) : p));
                      setEnv(next);
                    }}
                    data-testid={`rt-env-key-${i}`}
                  />
                ),
              },
              {
                title: 'Value',
                dataIndex: 'v',
                render: (_: unknown, __: unknown, i: number) => (
                  <Input
                    value={envEntries[i][1]}
                    onChange={(e) => {
                      const next = envEntries.map((p, j) => (j === i ? ([p[0], e.target.value] as [string, string]) : p));
                      setEnv(next);
                    }}
                    data-testid={`rt-env-val-${i}`}
                  />
                ),
              },
              {
                title: '',
                width: 40,
                render: (_: unknown, __: unknown, i: number) => (
                  <Button
                    type="text"
                    danger
                    size="small"
                    icon={<DeleteOutlined />}
                    onClick={() => setEnv(envEntries.filter((_, j) => j !== i))}
                    data-testid={`rt-env-del-${i}`}
                  />
                ),
              },
            ]}
          />
        )}
      </div>

      {/* Register existing ARN modal */}
      <Modal
        open={registerModalOpen}
        onCancel={() => setRegisterModalOpen(false)}
        onOk={handleRegister}
        okButtonProps={{ loading: registerRole.isPending, disabled: !byoArn.trim() }}
        title="Register existing IAM role"
        okText="Register"
      >
        <Alert
          type="info"
          showIcon
          message="The role's trust policy must allow bedrock-agentcore.amazonaws.com to assume it."
          style={{ marginBottom: 12 }}
        />
        <Form layout="vertical">
          <Form.Item label="Role ARN" required>
            <Input
              value={byoArn}
              onChange={(e) => setByoArn(e.target.value)}
              placeholder="arn:aws:iam::123456789012:role/MyAgentRole"
              data-testid="rt-role-byo-arn"
            />
          </Form.Item>
          <Form.Item label="Display name">
            <Input
              value={byoName}
              onChange={(e) => setByoName(e.target.value)}
              placeholder="auto-derived from ARN if blank"
              data-testid="rt-role-byo-name"
            />
          </Form.Item>
        </Form>
      </Modal>

      {/* Create scoped-template modal */}
      <Modal
        open={createModalOpen}
        onCancel={() => setCreateModalOpen(false)}
        onOk={handleCreateScoped}
        okButtonProps={{ loading: createScoped.isPending, disabled: !scopedName.trim() }}
        title="Create workspace-scoped runtime role"
        okText="Create"
      >
        <Alert
          type="success"
          showIcon
          message="A new IAM role with least-privilege access scoped to this workspace will be created in your AWS account."
          style={{ marginBottom: 12 }}
        />
        <Form layout="vertical">
          <Form.Item label="Role suffix (will be appended to a2tw-<env>-ws-<short>-)">
            <Input
              value={scopedName}
              onChange={(e) => setScopedName(e.target.value)}
              placeholder="e.g. default"
              data-testid="rt-role-scoped-name"
            />
          </Form.Item>
          <Text type="secondary" style={{ fontSize: 12 }}>
            Policy grants: Bedrock InvokeModel, ApplyGuardrail, KB Retrieve (tag-scoped),
            S3 workspace data, DynamoDB memory, workspace secrets, KMS, CloudWatch logs.
          </Text>
        </Form>
      </Modal>
    </Card>
  );
}

export default RuntimeConfigSection;
