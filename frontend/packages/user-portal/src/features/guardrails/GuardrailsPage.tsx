import React, { useState } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import {
  Card, Checkbox, Table, Button, Collapse, Divider, Form, Input, InputNumber, Modal, Select,
  Slider, Space, Tabs, Tag, Timeline, Empty, Badge, Typography, message,
} from 'antd';
import {
  PlusOutlined, SafetyCertificateOutlined, DeleteOutlined,
  WarningOutlined, CheckCircleOutlined, ExclamationCircleOutlined,
  CloudSyncOutlined, FilterOutlined, StopOutlined, LockOutlined,
} from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import {
  useGuardrails, useCreateGuardrail, useDeleteGuardrail,
  useEvaluateContent, useScanPrompt,
  useGuardrailViolations, useMandatoryGuardrails,
} from '@a2tw/api-client';
import { useAppStore } from '../../app/store';

const { Text } = Typography;

const HARM_TYPES = ['SEXUAL', 'VIOLENCE', 'HATE', 'INSULTS', 'MISCONDUCT', 'PROMPT_ATTACK'];
const STRENGTH_OPTIONS = [
  { value: 'NONE', label: 'None' }, { value: 'LOW', label: 'Low' },
  { value: 'MEDIUM', label: 'Medium' }, { value: 'HIGH', label: 'High' },
];
const PII_TYPES = [
  'EMAIL', 'PHONE', 'NAME', 'ADDRESS', 'AGE',
  'US_SOCIAL_SECURITY_NUMBER', 'US_PASSPORT_NUMBER', 'US_BANK_ACCOUNT_NUMBER', 'US_BANK_ROUTING_NUMBER',
  'CREDIT_DEBIT_CARD_NUMBER', 'CREDIT_DEBIT_CARD_CVV', 'CREDIT_DEBIT_CARD_EXPIRY',
  'IP_ADDRESS', 'MAC_ADDRESS', 'URL', 'USERNAME', 'PASSWORD', 'PIN',
  'AWS_ACCESS_KEY', 'AWS_SECRET_KEY',
  'DRIVER_ID', 'LICENSE_PLATE', 'VEHICLE_IDENTIFICATION_NUMBER',
  'UK_NATIONAL_HEALTH_SERVICE_NUMBER', 'UK_NATIONAL_INSURANCE_NUMBER',
  'CA_HEALTH_NUMBER', 'CA_SOCIAL_INSURANCE_NUMBER',
  'INTERNATIONAL_BANK_ACCOUNT_NUMBER', 'SWIFT_CODE',
];

function GuardrailsPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const basePath = location.pathname.startsWith('/admin') ? '/admin/guardrails' : '/guardrails';
  const user = useAppStore((s) => s.user);
  const isAdmin = (user?.role_level ?? 99) <= 1;

  const { data: guardrails, isLoading } = useGuardrails();
  const { data: violations } = useGuardrailViolations({ limit: 50 });
  const { data: mandatory } = useMandatoryGuardrails();
  const createGuardrail = useCreateGuardrail();
  const deleteGuardrail = useDeleteGuardrail();
  const evaluateContent = useEvaluateContent();
  const scanPrompt = useScanPrompt();
  const [createOpen, setCreateOpen] = useState(false);
  const [form] = Form.useForm();
  const [evalForm] = Form.useForm();
  const [evalResult, setEvalResult] = useState<any>(null);
  const [scanForm] = Form.useForm();
  const [scanResult, setScanResult] = useState<any>(null);

  // Create form state for Bedrock policies
  const [cfEnabled, setCfEnabled] = useState(true);
  const [contentFilters, setContentFilters] = useState(
    HARM_TYPES.map((t) => ({ type: t, input_strength: 'MEDIUM', output_strength: 'MEDIUM' }))
  );
  const [deniedTopics, setDeniedTopics] = useState<any[]>([]);
  const [piiEnabled, setPiiEnabled] = useState(false);
  const [piiEntities, setPiiEntities] = useState<string[]>([]);
  const [piiAction, setPiiAction] = useState('ANONYMIZE');

  const handleCreate = async () => {
    try {
      const values = await form.validateFields();
      const payload: any = {
        name: values.name,
        scope_type: values.scope_type,
        is_mandatory: values.is_mandatory ?? false,
        description: values.description || '',
      };
      if (cfEnabled) payload.content_filters = contentFilters;
      if (deniedTopics.length > 0) payload.denied_topics = deniedTopics;
      if (piiEnabled && piiEntities.length > 0) {
        payload.sensitive_info_filters = {
          pii_entities: piiEntities.map((t) => ({ type: t, action: piiAction })),
          regex_patterns: [],
        };
      }
      await createGuardrail.mutateAsync(payload);
      message.success('Guardrail created');
      setCreateOpen(false);
      form.resetFields();
      setDeniedTopics([]);
      setPiiEntities([]);
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.message || 'Failed');
    }
  };

  const handleEval = async () => {
    const values = await evalForm.validateFields();
    const result = await evaluateContent.mutateAsync(values);
    setEvalResult(result);
  };

  const handleScan = async () => {
    const values = await scanForm.validateFields();
    const result = await scanPrompt.mutateAsync(values);
    setScanResult(result);
  };

  const columns: any[] = [
    { title: 'Name', dataIndex: 'name', key: 'name', render: (v: string, r: any) => (
      <Space>
        {r.is_mandatory && <SafetyCertificateOutlined style={{ color: '#faad14' }} />}
        <a onClick={(e: any) => { e.stopPropagation(); navigate(`${basePath}/${r.id}`); }} style={{ fontWeight: 500 }}>{v}</a>
      </Space>
    )},
    { title: 'Scope', dataIndex: 'scope_type', key: 'scope_type', width: 90, render: (v: string) => <Tag color={v === 'input' ? 'blue' : v === 'output' ? 'green' : 'purple'}>{v}</Tag> },
    { title: 'Enforcement', dataIndex: 'is_mandatory', key: 'mandatory', width: 110, render: (v: boolean) => v ? <Tag color="red">Mandatory</Tag> : <Tag>Optional</Tag> },
    { title: 'Description', dataIndex: 'description', key: 'description', ellipsis: true, render: (v: string) => v || <Text type="secondary">—</Text> },
    { title: 'Policies', key: 'policies', width: 220, render: (_: any, r: any) => (
      <Space size={2} wrap>
        {r.content_filters?.length > 0 && <Tag color="volcano" style={{ fontSize: 10 }}><FilterOutlined /> Content</Tag>}
        {r.denied_topics?.length > 0 && <Tag color="red" style={{ fontSize: 10 }}><StopOutlined /> Topics ({r.denied_topics.length})</Tag>}
        {r.word_filters?.custom_words?.length > 0 && <Tag color="orange" style={{ fontSize: 10 }}>Words</Tag>}
        {r.sensitive_info_filters?.pii_entities?.length > 0 && <Tag color="purple" style={{ fontSize: 10 }}><LockOutlined /> PII ({r.sensitive_info_filters.pii_entities.length})</Tag>}
        {r.contextual_grounding && <Tag color="cyan" style={{ fontSize: 10 }}>Grounding</Tag>}
      </Space>
    )},
    { title: 'Bedrock', key: 'bedrock', width: 120, render: (_: any, r: any) => (
      r.sync_status === 'synced'
        ? <Tag icon={<CloudSyncOutlined />} color="success">v{r.bedrock_version}</Tag>
        : <Tag color="default">Not synced</Tag>
    )},
    { title: 'Created', dataIndex: 'created_at', key: 'created_at', width: 100, render: (v: string) => new Date(v).toLocaleDateString() },
  ];

  if (isAdmin) {
    columns.push({
      title: '', key: 'actions', width: 40,
      render: (_: any, record: any) => (
        <Button type="text" danger icon={<DeleteOutlined />} size="small"
          onClick={(e: any) => { e.stopPropagation(); Modal.confirm({ title: `Delete "${record.name}"?`, onOk: () => deleteGuardrail.mutate(record.id) }); }} />
      ),
    });
  }

  const violationList = Array.isArray(violations) ? violations : [];
  const mandatoryList = Array.isArray(mandatory) ? mandatory : [];

  // Merge mandatory guardrails into the table data (in case the backend
  // hasn't been updated yet to include them in the main list endpoint)
  const guardrailList = (() => {
    const fromApi: any[] = Array.isArray(guardrails) ? guardrails : [];
    const existingIds = new Set(fromApi.map((g) => g.id));
    const missing = mandatoryList.filter((g: any) => !existingIds.has(g.id));
    return [...missing, ...fromApi];
  })();

  return (
    <div>
      <PageHeader
        title="Safety Guardrails"
        subtitle="Configure and enforce safety policies for AI systems"
        extra={isAdmin && <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>Create Guardrail</Button>}
      />

      {mandatoryList.length > 0 && (
        <Card size="small" style={{ marginBottom: 16, background: '#fffbe6', border: '1px solid #ffe58f' }}>
          <Space wrap>
            <SafetyCertificateOutlined style={{ color: '#faad14', fontSize: 16 }} />
            <Text strong>{mandatoryList.length} mandatory guardrail{mandatoryList.length > 1 ? 's' : ''} enforced:</Text>
            {mandatoryList.map((g: any) => <Tag key={g.id} color="warning">{g.name}</Tag>)}
          </Space>
        </Card>
      )}

      <Tabs items={[
        {
          key: 'list',
          label: <span>Guardrails <Badge count={guardrailList.length} style={{ backgroundColor: '#8c8c8c' }} /></span>,
          children: <Table columns={columns} dataSource={guardrailList} loading={isLoading} rowKey="id" pagination={{ pageSize: 10 }}
            onRow={(record: any) => ({ onClick: () => navigate(`${basePath}/${record.id}`), style: { cursor: 'pointer' } })} />,
        },
        {
          key: 'violations',
          label: <span><WarningOutlined style={{ color: '#ff4d4f' }} /> Violations <Badge count={violationList.length} style={{ backgroundColor: '#ff4d4f' }} /></span>,
          children: violationList.length === 0 ? (
            <Empty description="No violations recorded" image={Empty.PRESENTED_IMAGE_SIMPLE} />
          ) : (
            <Timeline items={violationList.map((v: any) => ({
              color: v.violation_detail?.severity === 'critical' ? 'red' : 'orange',
              children: (
                <Space>
                  <Tag color={v.scope_type === 'input' ? 'blue' : 'green'}>{v.scope_type}</Tag>
                  <Tag color="red">{v.violation_detail?.subtype || v.violation_detail?.type || 'violation'}</Tag>
                  <Text type="secondary" style={{ fontSize: 11 }}>{new Date(v.occurred_at).toLocaleString()}</Text>
                </Space>
              ),
            }))} />
          ),
        },
        {
          key: 'evaluate', label: 'Test',
          children: (
            <Card size="small">
              <Form form={evalForm} layout="vertical" style={{ maxWidth: 500 }}>
                <Form.Item name="content" label="Content" rules={[{ required: true }]}>
                  <Input.TextArea rows={3} placeholder="Paste content to test..." />
                </Form.Item>
                <Form.Item name="scope_type" label="Scope" initialValue="input">
                  <Select options={[{ value: 'input', label: 'Input' }, { value: 'output', label: 'Output' }]} />
                </Form.Item>
                <Button type="primary" onClick={handleEval} loading={evaluateContent.isPending}>Evaluate</Button>
              </Form>
              {evalResult && (
                <Card size="small" style={{ marginTop: 12, background: evalResult.safe ? '#f6ffed' : '#fff2e8' }}>
                  <Space>{evalResult.safe ? <CheckCircleOutlined style={{ color: '#52c41a' }} /> : <ExclamationCircleOutlined style={{ color: '#ff4d4f' }} />}
                    <strong>{evalResult.safe ? 'Safe' : `${evalResult.violations?.length || 0} violation(s)`}</strong></Space>
                  {evalResult.violations?.map((v: any, i: number) => <Tag key={i} color="error">{v.subtype || v.type}</Tag>)}
                </Card>
              )}
            </Card>
          ),
        },
      ]} />

      {/* ── Create Guardrail Modal ── */}
      <Modal
        title="Create Guardrail"
        open={createOpen}
        onOk={handleCreate}
        onCancel={() => setCreateOpen(false)}
        confirmLoading={createGuardrail.isPending}
        width={640}
        okText="Create"
      >
        <Form form={form} layout="vertical" initialValues={{ scope_type: 'input', is_mandatory: false }}>
          <Form.Item name="name" label="Name" rules={[{ required: true }]}>
            <Input placeholder="e.g. PII Protection, No Financial Advice" />
          </Form.Item>
          <Form.Item name="description" label="Description">
            <Input.TextArea rows={2} placeholder="What this guardrail protects against..." />
          </Form.Item>
          <div style={{ display: 'flex', gap: 16 }}>
            <Form.Item name="scope_type" label="Scope" style={{ flex: 1 }}>
              <Select options={[
                { value: 'input', label: 'Input — user messages' },
                { value: 'output', label: 'Output — AI responses' },
                { value: 'behavioral', label: 'Behavioral — agent actions' },
              ]} />
            </Form.Item>
            <Form.Item name="is_mandatory" label="Enforcement" style={{ flex: 1 }}>
              <Select options={[
                { value: false, label: 'Optional' },
                { value: true, label: 'Mandatory (org-wide)' },
              ]} />
            </Form.Item>
          </div>

          <Divider style={{ margin: '12px 0' }}>Bedrock Policies</Divider>

          {/* Content Filters */}
          <Collapse ghost size="small" items={[{
            key: 'cf',
            label: <Space><Checkbox checked={cfEnabled} onChange={(e) => setCfEnabled(e.target.checked)} /><Text strong>Content Filters</Text><Text type="secondary">({HARM_TYPES.length} categories)</Text></Space>,
            children: cfEnabled ? (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8, fontSize: 12 }}>
                <Text strong>Category</Text><Text strong>Input</Text><Text strong>Output</Text>
                {contentFilters.map((f, idx) => (
                  <React.Fragment key={f.type}>
                    <Text>{f.type.charAt(0) + f.type.slice(1).toLowerCase().replace(/_/g, ' ')}</Text>
                    <Select size="small" value={f.input_strength} options={STRENGTH_OPTIONS}
                      onChange={(v) => { const u = [...contentFilters]; u[idx] = { ...u[idx], input_strength: v }; setContentFilters(u); }} />
                    <Select size="small" value={f.output_strength} options={STRENGTH_OPTIONS}
                      onChange={(v) => { const u = [...contentFilters]; u[idx] = { ...u[idx], output_strength: v }; setContentFilters(u); }} />
                  </React.Fragment>
                ))}
              </div>
            ) : <Text type="secondary">Disabled</Text>,
          }]} />

          {/* Denied Topics */}
          <Collapse ghost size="small" style={{ marginTop: 8 }} items={[{
            key: 'dt',
            label: <Space><Text strong>Denied Topics</Text><Badge count={deniedTopics.length} style={{ backgroundColor: deniedTopics.length ? '#ff4d4f' : '#d9d9d9' }} /></Space>,
            children: (
              <>
                {deniedTopics.map((t, idx) => (
                  <Card key={idx} size="small" style={{ marginBottom: 8 }}
                    extra={<Button type="text" danger size="small" icon={<DeleteOutlined />} onClick={() => setDeniedTopics(deniedTopics.filter((_, i) => i !== idx))} />}>
                    <Input placeholder="Topic name" value={t.name} style={{ marginBottom: 4 }}
                      onChange={(e) => { const u = [...deniedTopics]; u[idx] = { ...u[idx], name: e.target.value }; setDeniedTopics(u); }} />
                    <Input.TextArea placeholder="Definition — describe what should be blocked" value={t.definition} rows={2}
                      onChange={(e) => { const u = [...deniedTopics]; u[idx] = { ...u[idx], definition: e.target.value }; setDeniedTopics(u); }} />
                  </Card>
                ))}
                <Button type="dashed" size="small" icon={<PlusOutlined />} onClick={() => setDeniedTopics([...deniedTopics, { name: '', definition: '', examples: [] }])}>
                  Add Topic
                </Button>
              </>
            ),
          }]} />

          {/* PII */}
          <Collapse ghost size="small" style={{ marginTop: 8 }} items={[{
            key: 'pii',
            label: <Space><Checkbox checked={piiEnabled} onChange={(e) => setPiiEnabled(e.target.checked)} /><Text strong>Sensitive Information (PII)</Text></Space>,
            children: piiEnabled ? (
              <>
                <div style={{ marginBottom: 8 }}>
                  <Text type="secondary" style={{ fontSize: 12 }}>Action: </Text>
                  <Select size="small" value={piiAction} onChange={setPiiAction} style={{ width: 140 }}
                    options={[{ value: 'BLOCK', label: 'Block' }, { value: 'ANONYMIZE', label: 'Anonymize' }]} />
                </div>
                <Checkbox.Group value={piiEntities} onChange={(v) => setPiiEntities(v as string[])}>
                  <Space wrap size={[4, 4]}>
                    {PII_TYPES.map((t) => <Checkbox key={t} value={t} style={{ fontSize: 12 }}>{t.replace(/_/g, ' ')}</Checkbox>)}
                  </Space>
                </Checkbox.Group>
              </>
            ) : <Text type="secondary">Disabled</Text>,
          }]} />
        </Form>
      </Modal>
    </div>
  );
}

export default GuardrailsPage;
