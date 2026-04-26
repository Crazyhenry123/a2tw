import React, { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  Button, Card, Checkbox, Descriptions, Divider, Empty, Form, Input, InputNumber,
  Modal, Select, Slider, Space, Spin, Table, Tabs, Tag, Timeline, Typography, message,
} from 'antd';
import {
  ArrowLeftOutlined, CloudSyncOutlined, SafetyCertificateOutlined,
  DeleteOutlined, PlusOutlined, CheckCircleOutlined, WarningOutlined,
  LockOutlined, StopOutlined, EyeOutlined, FilterOutlined, FileProtectOutlined,
} from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import {
  useGuardrail, useUpdateGuardrail, useDeleteGuardrail, useSyncToBedrock,
  useGuardrailViolations, type Guardrail,
} from '@a2tw/api-client';
import { useAppStore } from '../../app/store';

const { Text, Title } = Typography;

const HARM_TYPES = ['SEXUAL', 'VIOLENCE', 'HATE', 'INSULTS', 'MISCONDUCT', 'PROMPT_ATTACK'];
const STRENGTH_LEVELS = ['NONE', 'LOW', 'MEDIUM', 'HIGH'];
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

function GuardrailDetailPage() {
  const { guardrailId } = useParams<{ guardrailId: string }>();
  const navigate = useNavigate();
  const user = useAppStore((s) => s.user);
  const isAdmin = (user?.role_level ?? 99) <= 1;

  const { data: guardrail, isLoading } = useGuardrail(guardrailId!);
  const updateGuardrail = useUpdateGuardrail();
  const deleteGuardrail = useDeleteGuardrail();
  const syncToBedrock = useSyncToBedrock();
  const { data: violations } = useGuardrailViolations({ guardrail_id: guardrailId });

  // Local form state
  const [contentFilters, setContentFilters] = useState<any[]>([]);
  const [deniedTopics, setDeniedTopics] = useState<any[]>([]);
  const [wordFilters, setWordFilters] = useState<any>({ managed_word_lists: [], custom_words: [] });
  const [piiEntities, setPiiEntities] = useState<any[]>([]);
  const [grounding, setGrounding] = useState({ grounding_threshold: 0.7, relevance_threshold: 0.7 });
  const [description, setDescription] = useState('');
  const [dirty, setDirty] = useState(false);

  // Load from guardrail data
  useEffect(() => {
    if (!guardrail) return;
    setContentFilters(guardrail.content_filters || HARM_TYPES.map((t) => ({ type: t, input_strength: 'MEDIUM', output_strength: 'MEDIUM' })));
    setDeniedTopics(guardrail.denied_topics || []);
    setWordFilters(guardrail.word_filters || { managed_word_lists: [], custom_words: [] });
    setPiiEntities(guardrail.sensitive_info_filters?.pii_entities || []);
    setGrounding(guardrail.contextual_grounding || { grounding_threshold: 0.7, relevance_threshold: 0.7 });
    setDescription(guardrail.description || '');
  }, [guardrail]);

  const handleSave = async () => {
    if (!guardrail) return;
    await updateGuardrail.mutateAsync({
      id: guardrail.id,
      description,
      content_filters: contentFilters,
      denied_topics: deniedTopics.length > 0 ? deniedTopics : undefined,
      word_filters: (wordFilters.managed_word_lists.length > 0 || wordFilters.custom_words.length > 0) ? wordFilters : undefined,
      sensitive_info_filters: piiEntities.length > 0 ? { pii_entities: piiEntities, regex_patterns: [] } : undefined,
      contextual_grounding: grounding,
    } as any);
    message.success('Guardrail updated');
    setDirty(false);
  };

  const handleSync = async () => {
    if (!guardrail) return;
    try {
      await syncToBedrock.mutateAsync(guardrail.id);
      message.success('Synced to Bedrock');
    } catch (err: any) {
      message.error(err?.response?.data?.detail || 'Sync failed');
    }
  };

  const handleDelete = async () => {
    if (!guardrail) return;
    await deleteGuardrail.mutateAsync(guardrail.id);
    message.success('Guardrail deleted');
    navigate(-1);
  };

  if (isLoading) return <Spin style={{ display: 'block', margin: '100px auto' }} />;
  if (!guardrail) return <Empty description="Guardrail not found" />;

  const violationList = Array.isArray(violations) ? violations : [];

  const strengthColor = (s: string) => ({ NONE: '#d9d9d9', LOW: '#52c41a', MEDIUM: '#faad14', HIGH: '#ff4d4f' })[s] || '#d9d9d9';

  return (
    <div>
      <PageHeader
        title={
          <Space>
            <Button type="text" icon={<ArrowLeftOutlined />} onClick={() => navigate(-1)} />
            <SafetyCertificateOutlined style={{ color: guardrail.is_mandatory ? '#faad14' : '#1677ff' }} />
            {guardrail.name}
            {guardrail.is_mandatory && <Tag color="warning">Mandatory</Tag>}
            <Tag>{guardrail.scope_type}</Tag>
          </Space>
        }
        subtitle={description || 'No description'}
        extra={
          <Space>
            {guardrail.sync_status === 'synced' ? (
              <Tag icon={<CheckCircleOutlined />} color="success">Synced to Bedrock (v{guardrail.bedrock_version})</Tag>
            ) : (
              <Tag color="default">Not synced</Tag>
            )}
            {isAdmin && (
              <>
                <Button icon={<CloudSyncOutlined />} onClick={handleSync} loading={syncToBedrock.isPending}>
                  Sync to Bedrock
                </Button>
                {dirty && <Button type="primary" onClick={handleSave} loading={updateGuardrail.isPending}>Save Changes</Button>}
                <Button danger icon={<DeleteOutlined />} onClick={() => Modal.confirm({ title: 'Delete guardrail?', onOk: handleDelete })} />
              </>
            )}
          </Space>
        }
      />

      {/* Description */}
      {isAdmin && (
        <Card size="small" style={{ marginBottom: 16 }}>
          <Text strong>Description</Text>
          <Input.TextArea
            value={description}
            onChange={(e) => { setDescription(e.target.value); setDirty(true); }}
            rows={2}
            placeholder="Describe this guardrail's purpose..."
            disabled={!isAdmin}
            style={{ marginTop: 8 }}
          />
        </Card>
      )}

      <Tabs items={[
        {
          key: 'content',
          label: <span><FilterOutlined /> Content Filters</span>,
          children: (
            <Card size="small">
              <Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>
                Configure how the guardrail handles harmful content categories. Each type can be set to None, Low, Medium, or High sensitivity.
              </Text>
              <Table
                dataSource={contentFilters}
                rowKey="type"
                pagination={false}
                size="small"
                columns={[
                  { title: 'Harm Category', dataIndex: 'type', width: 200, render: (v: string) => (
                    <Text strong>{v.charAt(0) + v.slice(1).toLowerCase().replace(/_/g, ' ')}</Text>
                  )},
                  { title: 'Input Strength', dataIndex: 'input_strength', width: 180, render: (v: string, _: any, idx: number) => (
                    <Select value={v} disabled={!isAdmin} style={{ width: 140 }} onChange={(val) => {
                      const updated = [...contentFilters]; updated[idx] = { ...updated[idx], input_strength: val };
                      setContentFilters(updated); setDirty(true);
                    }} options={STRENGTH_LEVELS.map((s) => ({ value: s, label: <span><span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 4, backgroundColor: strengthColor(s), marginRight: 6 }} />{s}</span> }))} />
                  )},
                  { title: 'Output Strength', dataIndex: 'output_strength', width: 180, render: (v: string, record: any, idx: number) => (
                    record.type === 'PROMPT_ATTACK' ? (
                      <Select value="NONE" disabled style={{ width: 140 }} options={[{ value: 'NONE', label: 'NONE (required)' }]} />
                    ) : (
                      <Select value={v} disabled={!isAdmin} style={{ width: 140 }} onChange={(val) => {
                        const updated = [...contentFilters]; updated[idx] = { ...updated[idx], output_strength: val };
                        setContentFilters(updated); setDirty(true);
                      }} options={STRENGTH_LEVELS.map((s) => ({ value: s, label: <span><span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 4, backgroundColor: strengthColor(s), marginRight: 6 }} />{s}</span> }))} />
                    )
                  )},
                ]}
              />
            </Card>
          ),
        },
        {
          key: 'topics',
          label: <span><StopOutlined /> Denied Topics ({deniedTopics.length})</span>,
          children: (
            <Card size="small">
              <Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>
                Define topics the AI must refuse to discuss. Uses semantic matching, not just keywords.
              </Text>
              {deniedTopics.map((topic, idx) => (
                <Card key={idx} size="small" style={{ marginBottom: 8 }} extra={isAdmin && (
                  <Button type="text" danger size="small" icon={<DeleteOutlined />}
                    onClick={() => { setDeniedTopics(deniedTopics.filter((_, i) => i !== idx)); setDirty(true); }} />
                )}>
                  <Descriptions column={1} size="small">
                    <Descriptions.Item label="Topic">
                      {isAdmin ? <Input value={topic.name} onChange={(e) => { const u = [...deniedTopics]; u[idx] = { ...u[idx], name: e.target.value }; setDeniedTopics(u); setDirty(true); }} /> : <Text strong>{topic.name}</Text>}
                    </Descriptions.Item>
                    <Descriptions.Item label="Definition">
                      {isAdmin ? <Input.TextArea value={topic.definition} rows={2} onChange={(e) => { const u = [...deniedTopics]; u[idx] = { ...u[idx], definition: e.target.value }; setDeniedTopics(u); setDirty(true); }} /> : <Text>{topic.definition}</Text>}
                    </Descriptions.Item>
                    <Descriptions.Item label="Examples">
                      {isAdmin ? <Select mode="tags" value={topic.examples || []} style={{ width: '100%' }} onChange={(vals) => { const u = [...deniedTopics]; u[idx] = { ...u[idx], examples: vals }; setDeniedTopics(u); setDirty(true); }} placeholder="Type example phrases and press Enter" /> : (topic.examples || []).map((e: string, i: number) => <Tag key={i}>{e}</Tag>)}
                    </Descriptions.Item>
                  </Descriptions>
                </Card>
              ))}
              {isAdmin && (
                <Button type="dashed" icon={<PlusOutlined />} block onClick={() => {
                  setDeniedTopics([...deniedTopics, { name: '', definition: '', examples: [] }]); setDirty(true);
                }}>Add Denied Topic</Button>
              )}
              {deniedTopics.length === 0 && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No denied topics configured" />}
            </Card>
          ),
        },
        {
          key: 'words',
          label: <span><FileProtectOutlined /> Word Filters</span>,
          children: (
            <Card size="small">
              <Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>
                Block specific words, phrases, or managed profanity lists.
              </Text>
              <div style={{ marginBottom: 16 }}>
                <Text strong style={{ display: 'block', marginBottom: 8 }}>Managed Lists</Text>
                <Checkbox.Group value={wordFilters.managed_word_lists} disabled={!isAdmin}
                  onChange={(vals) => { setWordFilters({ ...wordFilters, managed_word_lists: vals as string[] }); setDirty(true); }}>
                  <Space direction="vertical">
                    <Checkbox value="PROFANITY">Profanity filter</Checkbox>
                  </Space>
                </Checkbox.Group>
              </div>
              <div>
                <Text strong style={{ display: 'block', marginBottom: 8 }}>Custom Blocked Words</Text>
                <Select mode="tags" value={wordFilters.custom_words} style={{ width: '100%' }} disabled={!isAdmin}
                  onChange={(vals) => { setWordFilters({ ...wordFilters, custom_words: vals }); setDirty(true); }}
                  placeholder="Type words/phrases and press Enter"
                />
              </div>
            </Card>
          ),
        },
        {
          key: 'pii',
          label: <span><LockOutlined /> Sensitive Info ({piiEntities.length})</span>,
          children: (
            <Card size="small">
              <Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>
                Detect and handle personally identifiable information (PII). Choose to block or anonymize each type.
              </Text>
              <Table
                dataSource={PII_TYPES.map((t) => {
                  const existing = piiEntities.find((e) => e.type === t);
                  return { type: t, enabled: !!existing, action: existing?.action || 'ANONYMIZE' };
                })}
                rowKey="type"
                pagination={false}
                size="small"
                columns={[
                  { title: 'PII Type', dataIndex: 'type', render: (v: string) => <Text>{v.replace(/_/g, ' ')}</Text> },
                  { title: 'Enabled', dataIndex: 'enabled', width: 100, render: (v: boolean, record: any) => (
                    <Checkbox checked={v} disabled={!isAdmin} onChange={(e) => {
                      if (e.target.checked) {
                        setPiiEntities([...piiEntities, { type: record.type, action: record.action }]);
                      } else {
                        setPiiEntities(piiEntities.filter((p) => p.type !== record.type));
                      }
                      setDirty(true);
                    }} />
                  )},
                  { title: 'Action', dataIndex: 'action', width: 160, render: (v: string, record: any) => (
                    <Select value={v} disabled={!isAdmin || !record.enabled} style={{ width: 130 }} onChange={(val) => {
                      setPiiEntities(piiEntities.map((p) => p.type === record.type ? { ...p, action: val } : p));
                      setDirty(true);
                    }} options={[{ value: 'BLOCK', label: 'Block' }, { value: 'ANONYMIZE', label: 'Anonymize' }]} />
                  )},
                ]}
              />
            </Card>
          ),
        },
        {
          key: 'grounding',
          label: <span><EyeOutlined /> Contextual Grounding</span>,
          children: (
            <Card size="small">
              <Text type="secondary" style={{ display: 'block', marginBottom: 16 }}>
                Ensure AI responses are factually grounded in source documents and relevant to the query.
              </Text>
              <div style={{ maxWidth: 400 }}>
                <Text strong>Grounding Threshold</Text>
                <Text type="secondary" style={{ display: 'block', fontSize: 12, marginBottom: 4 }}>
                  How closely the response must match the source content
                </Text>
                <Slider value={grounding.grounding_threshold} min={0} max={1} step={0.05} disabled={!isAdmin}
                  marks={{ 0: '0%', 0.5: '50%', 0.7: '70%', 1: '100%' }}
                  onChange={(v) => { setGrounding({ ...grounding, grounding_threshold: v }); setDirty(true); }} />

                <Text strong style={{ marginTop: 16, display: 'block' }}>Relevance Threshold</Text>
                <Text type="secondary" style={{ display: 'block', fontSize: 12, marginBottom: 4 }}>
                  How relevant the response must be to the user's query
                </Text>
                <Slider value={grounding.relevance_threshold} min={0} max={1} step={0.05} disabled={!isAdmin}
                  marks={{ 0: '0%', 0.5: '50%', 0.7: '70%', 1: '100%' }}
                  onChange={(v) => { setGrounding({ ...grounding, relevance_threshold: v }); setDirty(true); }} />
              </div>
            </Card>
          ),
        },
        {
          key: 'violations',
          label: <span><WarningOutlined style={{ color: '#ff4d4f' }} /> Violations ({violationList.length})</span>,
          children: violationList.length === 0 ? (
            <Empty description="No violations recorded for this guardrail" image={Empty.PRESENTED_IMAGE_SIMPLE} />
          ) : (
            <Timeline items={violationList.map((v: any) => ({
              color: v.violation_detail?.severity === 'critical' ? 'red' : 'orange',
              children: (
                <div>
                  <Space>
                    <Tag color={v.scope_type === 'input' ? 'blue' : 'green'}>{v.scope_type}</Tag>
                    <Tag color="red">{v.violation_detail?.subtype || v.violation_detail?.type || 'violation'}</Tag>
                    <Text type="secondary" style={{ fontSize: 11 }}>{new Date(v.occurred_at).toLocaleString()}</Text>
                  </Space>
                </div>
              ),
            }))} />
          ),
        },
        {
          key: 'info',
          label: 'Details',
          children: (
            <Card size="small">
              <Descriptions column={2} size="small" bordered>
                <Descriptions.Item label="ID"><Text copyable style={{ fontSize: 11 }}>{guardrail.id}</Text></Descriptions.Item>
                <Descriptions.Item label="Owner"><Text style={{ fontSize: 11 }}>{guardrail.owner_id.slice(0, 12)}...</Text></Descriptions.Item>
                <Descriptions.Item label="Scope"><Tag>{guardrail.scope_type}</Tag></Descriptions.Item>
                <Descriptions.Item label="Mandatory">{guardrail.is_mandatory ? <Tag color="warning">Yes</Tag> : <Tag>No</Tag>}</Descriptions.Item>
                <Descriptions.Item label="Created">{new Date(guardrail.created_at).toLocaleString()}</Descriptions.Item>
                <Descriptions.Item label="Updated">{new Date(guardrail.updated_at).toLocaleString()}</Descriptions.Item>
                {guardrail.bedrock_guardrail_id && (
                  <>
                    <Descriptions.Item label="Bedrock ID"><Text copyable style={{ fontSize: 11 }}>{guardrail.bedrock_guardrail_id}</Text></Descriptions.Item>
                    <Descriptions.Item label="Bedrock Version">{guardrail.bedrock_version}</Descriptions.Item>
                    <Descriptions.Item label="Last Synced" span={2}>{guardrail.last_synced_at ? new Date(guardrail.last_synced_at).toLocaleString() : '—'}</Descriptions.Item>
                  </>
                )}
              </Descriptions>
            </Card>
          ),
        },
      ]} />
    </div>
  );
}

export default GuardrailDetailPage;
