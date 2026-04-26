import React, { useEffect, useState } from 'react';
import {
  Button,
  Card,
  Checkbox,
  Col,
  Divider,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Row,
  Select,
  Slider,
  Space,
  Spin,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from 'antd';
import {
  ApiOutlined,
  DeleteOutlined,
  PlusOutlined,
  SaveOutlined,
  ThunderboltOutlined,
  ToolOutlined,
} from '@ant-design/icons';
import { useParams, useNavigate } from 'react-router-dom';
import { PageHeader, StatusBadge } from '@a2tw/design-system';
import {
  useAgent,
  useUpdateAgent,
  useDeleteAgent,
  useBindSkills,
  useBindTools,
  useUpdateHarness,
  useSkillMarketplace,
  useToolMarketplace,
  useCedarPolicies,
} from '@a2tw/api-client';

const { Text, Paragraph } = Typography;
const { TextArea } = Input;

function AgentDetailPage() {
  const { agentId } = useParams<{ agentId: string }>();
  const navigate = useNavigate();

  const { data: agent, isLoading } = useAgent(agentId!);
  const updateAgent = useUpdateAgent();
  const deleteAgent = useDeleteAgent();
  const bindSkills = useBindSkills();
  const updateHarness = useUpdateHarness();
  const { data: marketplaceData, isLoading: skillsMarketLoading } = useSkillMarketplace();
  const { data: cedarPolicies } = useCedarPolicies();

  const [overviewForm] = Form.useForm();
  const [harnessForm] = Form.useForm();
  const [skillModalOpen, setSkillModalOpen] = useState(false);
  const [selectedSkillIds, setSelectedSkillIds] = useState<string[]>([]);
  const [toolModalOpen, setToolModalOpen] = useState(false);
  const [selectedToolIds, setSelectedToolIds] = useState<string[]>([]);

  const bindTools = useBindTools();
  const { data: toolMarketplaceData, isLoading: toolsMarketLoading } = useToolMarketplace();
  const marketplaceSkills = marketplaceData?.items ?? [];
  const marketplaceTools = toolMarketplaceData?.items ?? [];

  // Sync form values when agent data loads
  useEffect(() => {
    if (agent) {
      overviewForm.setFieldsValue({
        name: agent.name,
        description: agent.description,
        role_type: agent.role_type,
        model_id: agent.model_id,
        system_prompt: agent.system_prompt,
      });
      const h = agent.harness ?? {} as Record<string, any>;
      harnessForm.setFieldsValue({
        input_format: h.input_spec?.format ?? 'text',
        input_max_length: h.input_spec?.max_length ?? undefined,
        input_required_fields: h.input_spec?.required_fields ?? [],
        output_format: h.output_spec?.format ?? 'text',
        output_max_length: h.output_spec?.max_length ?? undefined,
        tool_failure_strategy: h.tool_failure?.strategy ?? 'retry',
        tool_failure_max_retries: h.tool_failure?.max_retries ?? 3,
        tool_failure_retry_interval: h.tool_failure?.retry_interval_ms ?? 1000,
        step_timeout: h.timeout?.step_timeout_ms ?? 30000,
        total_timeout: h.timeout?.total_timeout_ms ?? 300000,
        prohibited_actions: h.boundaries?.prohibited_actions ?? [],
        resource_whitelist: h.boundaries?.resource_whitelist ?? [],
      });
      setSelectedSkillIds(agent.skills?.map((s) => s.skill_id) ?? []);
      setSelectedToolIds(agent.tools?.map((t) => t.tool_id) ?? []);
    }
  }, [agent, overviewForm, harnessForm]);

  const handleOverviewSave = async () => {
    try {
      const values = await overviewForm.validateFields();
      await updateAgent.mutateAsync({ id: agentId!, ...values });
      message.success('Assistant updated');
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.message || 'Failed to update assistant');
    }
  };

  const handleDelete = async () => {
    try {
      await deleteAgent.mutateAsync(agentId!);
      message.success('Assistant deleted');
      navigate('/personas');
    } catch {
      message.error('Failed to delete assistant');
    }
  };

  const handleBindSkills = async () => {
    try {
      await bindSkills.mutateAsync({
        agentId: agentId!,
        skillIds: selectedSkillIds,
      });
      message.success('Skills updated');
      setSkillModalOpen(false);
    } catch {
      message.error('Failed to update skills');
    }
  };

  const handleBindTools = async () => {
    try {
      await bindTools.mutateAsync({
        agentId: agentId!,
        toolIds: selectedToolIds,
      });
      message.success('Tools updated');
      setToolModalOpen(false);
    } catch {
      message.error('Failed to update tools');
    }
  };

  const formatMs = (ms: number | undefined): string => {
    if (!ms) return '';
    if (ms < 1000) return `${ms}ms`;
    const secs = ms / 1000;
    if (secs < 60) return `${secs}s`;
    const mins = Math.floor(secs / 60);
    const remSecs = secs % 60;
    return remSecs ? `${mins}m ${remSecs}s` : `${mins}m`;
  };

  const handleHarnessSave = async () => {
    try {
      const values = await harnessForm.validateFields();

      await updateHarness.mutateAsync({
        agentId: agentId!,
        harness: {
          input_spec: {
            format: values.input_format,
            max_length: values.input_max_length ?? null,
            required_fields: values.input_required_fields ?? [],
          },
          output_spec: {
            format: values.output_format,
            max_length: values.output_max_length ?? null,
          },
          tool_failure: {
            strategy: values.tool_failure_strategy,
            max_retries: values.tool_failure_max_retries ?? 3,
            retry_interval_ms: values.tool_failure_retry_interval ?? 1000,
          },
          timeout: {
            step_timeout_ms: values.step_timeout ?? 30000,
            total_timeout_ms: values.total_timeout ?? 300000,
          },
          boundaries: {
            prohibited_actions: values.prohibited_actions ?? [],
            resource_whitelist: values.resource_whitelist ?? [],
          },
        },
      });
      message.success('Harness configuration saved');
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.message || 'Failed to save harness');
    }
  };

  if (isLoading || !agent || !agentId) {
    return (
      <div
        style={{
          display: 'flex',
          justifyContent: 'center',
          paddingTop: 100,
        }}
      >
        <Spin size="large" />
      </div>
    );
  }

  const tabItems = [
    {
      key: 'overview',
      label: 'Overview',
      children: (
        <Card>
          <Form form={overviewForm} layout="vertical">
            <Row gutter={24}>
              <Col xs={24} md={12}>
                <Form.Item
                  name="name"
                  label="Name"
                  rules={[{ required: true, message: 'Name is required' }]}
                >
                  <Input />
                </Form.Item>
              </Col>
              <Col xs={24} md={12}>
                <Form.Item name="role_type" label="Role Type">
                  <Select
                    options={[
                      { value: 'general', label: 'General' },
                      { value: 'coder', label: 'Coder' },
                      { value: 'reviewer', label: 'Reviewer' },
                      { value: 'researcher', label: 'Researcher' },
                      { value: 'analyst', label: 'Analyst' },
                      { value: 'writer', label: 'Writer' },
                    ]}
                  />
                </Form.Item>
              </Col>
            </Row>

            <Form.Item name="description" label="Description">
              <Input />
            </Form.Item>

            <Form.Item name="model_id" label="Model">
              <Input />
            </Form.Item>

            <Form.Item name="system_prompt" label="System Prompt">
              <TextArea rows={6} />
            </Form.Item>

            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
              }}
            >
              <Space>
                <Text type="secondary">Status:</Text>
                <Select
                  value={agent.status}
                  size="small"
                  style={{ width: 120 }}
                  onChange={async (val) => {
                    try {
                      await updateAgent.mutateAsync({ id: agent.id, status: val });
                      message.success(`Status changed to ${val}`);
                    } catch { message.error('Failed to update status'); }
                  }}
                  options={[
                    { value: 'draft', label: 'Draft' },
                    { value: 'ready', label: 'Ready' },
                    { value: 'running', label: 'Running' },
                    { value: 'disabled', label: 'Disabled' },
                  ]}
                />
              </Space>
              <Space>
                <Popconfirm
                  title="Delete assistant"
                  description="This action cannot be undone. All configurations will be lost."
                  onConfirm={handleDelete}
                  okText="Delete"
                  okButtonProps={{ danger: true }}
                >
                  <Button
                    danger
                    icon={<DeleteOutlined />}
                    loading={deleteAgent.isPending}
                  >
                    Delete
                  </Button>
                </Popconfirm>
                <Button
                  type="primary"
                  icon={<SaveOutlined />}
                  onClick={handleOverviewSave}
                  loading={updateAgent.isPending}
                >
                  Save Changes
                </Button>
              </Space>
            </div>
          </Form>
        </Card>
      ),
    },
    {
      key: 'skills',
      label: (
        <span>
          <ToolOutlined style={{ marginRight: 4 }} />
          Skills
        </span>
      ),
      children: (
        <Card>
          <div style={{ marginBottom: 16 }}>
            <Text strong>Bound Skills</Text>
          </div>

          {agent.skills && agent.skills.length > 0 ? (
            <Space size={[8, 8]} wrap style={{ marginBottom: 16 }}>
              {agent.skills.map((skill) => (
                <Tag key={skill.skill_id} color="blue">
                  {skill.name}
                </Tag>
              ))}
            </Space>
          ) : (
            <Paragraph type="secondary" style={{ marginBottom: 16 }}>
              No skills bound to this assistant.
            </Paragraph>
          )}

          <div>
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => setSkillModalOpen(true)}
            >
              Add Skills
            </Button>
          </div>

          <Modal
            title="Skill Marketplace"
            open={skillModalOpen}
            onOk={handleBindSkills}
            onCancel={() => setSkillModalOpen(false)}
            confirmLoading={bindSkills.isPending}
            okText="Bind Selected Skills"
            width={640}
          >
            <Paragraph type="secondary" style={{ marginBottom: 16 }}>
              Select skills to bind to this assistant. Currently bound skills are
              pre-checked.
            </Paragraph>

            {skillsMarketLoading ? (
              <Spin style={{ display: 'block', margin: '24px auto' }} />
            ) : marketplaceSkills.length === 0 ? (
              <Text type="secondary">No skills available in the marketplace.</Text>
            ) : (
              <Space direction="vertical" style={{ width: '100%' }}>
                {marketplaceSkills.map((skill) => (
                  <Card key={skill.id} size="small">
                    <Checkbox
                      checked={selectedSkillIds.includes(skill.id)}
                      onChange={(e) => {
                        if (e.target.checked) {
                          setSelectedSkillIds((prev) => [...prev, skill.id]);
                        } else {
                          setSelectedSkillIds((prev) =>
                            prev.filter((id) => id !== skill.id),
                          );
                        }
                      }}
                    >
                      <Text strong>{skill.name}</Text>
                      {skill.category && (
                        <Tag style={{ marginLeft: 8 }}>{skill.category}</Tag>
                      )}
                    </Checkbox>
                    {skill.description && (
                      <Paragraph
                        type="secondary"
                        style={{ margin: '4px 0 0 24px', fontSize: 13 }}
                        ellipsis={{ rows: 2 }}
                      >
                        {skill.description}
                      </Paragraph>
                    )}
                  </Card>
                ))}
              </Space>
            )}
          </Modal>
        </Card>
      ),
    },
    {
      key: 'tools',
      label: (
        <span>
          <ApiOutlined style={{ marginRight: 4 }} />
          Tools
        </span>
      ),
      children: (
        <Card>
          <div style={{ marginBottom: 16 }}>
            <Text strong>Bound Tools</Text>
          </div>

          {agent.tools && agent.tools.length > 0 ? (
            <Space size={[8, 8]} wrap style={{ marginBottom: 16 }}>
              {agent.tools.map((tool) => (
                <Tag key={tool.tool_id} color="purple">
                  {tool.name}
                </Tag>
              ))}
            </Space>
          ) : (
            <Paragraph type="secondary" style={{ marginBottom: 16 }}>
              No tools bound to this assistant.
            </Paragraph>
          )}

          <div>
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => setToolModalOpen(true)}
            >
              Add Tools
            </Button>
          </div>

          <Modal
            title="Tool Marketplace"
            open={toolModalOpen}
            onOk={handleBindTools}
            onCancel={() => {
              if (bindTools.isPending) return;
              setToolModalOpen(false);
            }}
            confirmLoading={bindTools.isPending}
            cancelButtonProps={{ disabled: bindTools.isPending }}
            maskClosable={!bindTools.isPending}
            closable={!bindTools.isPending}
            okText="Bind Selected Tools"
            width={640}
          >
            <Paragraph type="secondary" style={{ marginBottom: 16 }}>
              Select tools to bind to this assistant. Currently bound tools are
              pre-checked.
            </Paragraph>

            {toolsMarketLoading ? (
              <Spin style={{ display: 'block', margin: '24px auto' }} />
            ) : marketplaceTools.length === 0 ? (
              <Text type="secondary">No tools available in the marketplace.</Text>
            ) : (
              <Space direction="vertical" style={{ width: '100%' }}>
                {marketplaceTools.map((tool) => (
                  <Card key={tool.id} size="small">
                    <Checkbox
                      checked={selectedToolIds.includes(tool.id)}
                      onChange={(e) => {
                        if (e.target.checked) {
                          setSelectedToolIds((prev) => [...prev, tool.id]);
                        } else {
                          setSelectedToolIds((prev) =>
                            prev.filter((id) => id !== tool.id),
                          );
                        }
                      }}
                    >
                      <Text strong>{tool.name}</Text>
                      {tool.category && (
                        <Tag style={{ marginLeft: 8 }}>{tool.category}</Tag>
                      )}
                    </Checkbox>
                    {tool.description && (
                      <Paragraph
                        type="secondary"
                        style={{ margin: '4px 0 0 24px', fontSize: 13 }}
                        ellipsis={{ rows: 2 }}
                      >
                        {tool.description}
                      </Paragraph>
                    )}
                  </Card>
                ))}
              </Space>
            )}
          </Modal>
        </Card>
      ),
    },
    {
      key: 'harness',
      label: (
        <span>
          <ThunderboltOutlined style={{ marginRight: 4 }} />
          Harness
        </span>
      ),
      children: (
        <Card>
          <Form form={harnessForm} layout="vertical">
            {/* ---- Input Spec ---- */}
            <Divider orientation="left">Input Spec</Divider>
            <Row gutter={24}>
              <Col xs={24} md={8}>
                <Form.Item
                  name="input_format"
                  label="Format"
                  rules={[{ required: true, message: 'Select an input format' }]}
                >
                  <Select
                    options={[
                      { value: 'text', label: 'Text' },
                      { value: 'json', label: 'JSON' },
                      { value: 'multimodal', label: 'Multimodal' },
                    ]}
                  />
                </Form.Item>
              </Col>
              <Col xs={24} md={8}>
                <Form.Item
                  name="input_max_length"
                  label="Max Length"
                  help="Maximum character length for input"
                >
                  <InputNumber min={1} style={{ width: '100%' }} placeholder="No limit" />
                </Form.Item>
              </Col>
              <Col xs={24} md={8}>
                <Form.Item
                  name="input_required_fields"
                  label="Required Fields"
                  help="Type a field name and press Enter"
                >
                  <Select mode="tags" placeholder="e.g. query, context" />
                </Form.Item>
              </Col>
            </Row>

            {/* ---- Output Spec ---- */}
            <Divider orientation="left">Output Spec</Divider>
            <Row gutter={24}>
              <Col xs={24} md={12}>
                <Form.Item
                  name="output_format"
                  label="Format"
                  rules={[{ required: true, message: 'Select an output format' }]}
                >
                  <Select
                    options={[
                      { value: 'text', label: 'Text' },
                      { value: 'json', label: 'JSON' },
                      { value: 'markdown', label: 'Markdown' },
                    ]}
                  />
                </Form.Item>
              </Col>
              <Col xs={24} md={12}>
                <Form.Item
                  name="output_max_length"
                  label="Max Length"
                  help="Maximum character length for output"
                >
                  <InputNumber min={1} style={{ width: '100%' }} placeholder="No limit" />
                </Form.Item>
              </Col>
            </Row>

            {/* ---- Tool Failure Handling ---- */}
            <Divider orientation="left">Tool Failure Handling</Divider>
            <Row gutter={24}>
              <Col xs={24} md={8}>
                <Form.Item
                  name="tool_failure_strategy"
                  label="Strategy"
                  rules={[{ required: true, message: 'Select a strategy' }]}
                >
                  <Select
                    options={[
                      { value: 'retry', label: 'Retry' },
                      { value: 'skip', label: 'Skip' },
                      { value: 'fallback', label: 'Fallback' },
                    ]}
                  />
                </Form.Item>
              </Col>
              <Col xs={24} md={8}>
                <Form.Item name="tool_failure_max_retries" label="Max Retries">
                  <Slider min={0} max={5} marks={{ 0: '0', 1: '1', 2: '2', 3: '3', 4: '4', 5: '5' }} />
                </Form.Item>
              </Col>
              <Col xs={24} md={8}>
                <Form.Item
                  name="tool_failure_retry_interval"
                  label="Retry Interval"
                  help="Delay between retries"
                >
                  <InputNumber min={100} step={100} style={{ width: '100%' }} addonAfter="ms" />
                </Form.Item>
              </Col>
            </Row>

            {/* ---- Timeout ---- */}
            <Divider orientation="left">Timeout</Divider>
            <Row gutter={24}>
              <Col xs={24} md={12}>
                <Form.Item noStyle shouldUpdate={(prev, cur) => prev.step_timeout !== cur.step_timeout}>
                  {({ getFieldValue }) => (
                    <Form.Item
                      name="step_timeout"
                      label="Step Timeout"
                      help={`Per-step limit${getFieldValue('step_timeout') ? ': ' + formatMs(getFieldValue('step_timeout')) : ''}`}
                    >
                      <InputNumber min={1000} step={1000} style={{ width: '100%' }} addonAfter="ms" />
                    </Form.Item>
                  )}
                </Form.Item>
              </Col>
              <Col xs={24} md={12}>
                <Form.Item noStyle shouldUpdate={(prev, cur) => prev.total_timeout !== cur.total_timeout}>
                  {({ getFieldValue }) => (
                    <Form.Item
                      name="total_timeout"
                      label="Total Timeout"
                      help={`Overall execution limit${getFieldValue('total_timeout') ? ': ' + formatMs(getFieldValue('total_timeout')) : ''}`}
                    >
                      <InputNumber min={1000} step={1000} style={{ width: '100%' }} addonAfter="ms" />
                    </Form.Item>
                  )}
                </Form.Item>
              </Col>
            </Row>

            {/* ---- Boundaries ---- */}
            <Divider orientation="left">Boundaries</Divider>
            <Row gutter={24}>
              <Col xs={24} md={12}>
                <Form.Item
                  name="prohibited_actions"
                  label="Prohibited Actions"
                  help="Actions the agent must never perform"
                >
                  <Select mode="tags" placeholder="e.g. delete_user, drop_table" />
                </Form.Item>
              </Col>
              <Col xs={24} md={12}>
                <Form.Item
                  name="resource_whitelist"
                  label="Resource Whitelist"
                  help="Resources the agent is allowed to access"
                >
                  <Select mode="tags" placeholder="e.g. s3://bucket, https://api.example.com" />
                </Form.Item>
              </Col>
            </Row>

            <div style={{ textAlign: 'right', marginTop: 24 }}>
              <Button
                type="primary"
                icon={<SaveOutlined />}
                onClick={handleHarnessSave}
                loading={updateHarness.isPending}
              >
                Save Harness
              </Button>
            </div>
          </Form>

          <Divider />
          <Typography.Title level={5}>Applicable Policies</Typography.Title>
          <Typography.Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>
            Cedar policies applied to this agent by your organization and department.
          </Typography.Text>
          <Table
            columns={[
              { title: 'Scope', dataIndex: 'scope_level', key: 'scope_level', width: 120, render: (v: string) => <Tag>{v}</Tag> },
              { title: 'Status', dataIndex: 'status', key: 'status', width: 100, render: (v: string) => <Tag color={v === 'active' ? 'success' : v === 'draft' ? 'default' : 'warning'}>{v}</Tag> },
              { title: 'Policy', dataIndex: 'cedar_text', key: 'cedar_text', ellipsis: true, render: (v: string) => <Text code>{v?.substring(0, 60)}{v && v.length > 60 ? '...' : ''}</Text> },
            ]}
            dataSource={(Array.isArray(cedarPolicies) ? cedarPolicies : []).filter((p: any) => p.status === 'active')}
            rowKey="id"
            size="small"
            pagination={false}
          />
        </Card>
      ),
    },
  ];

  return (
    <div>
      <PageHeader
        title={agent.name}
        subtitle={agent.description || `${agent.role_type} assistant`}
        breadcrumbs={[
          { title: 'Personas', href: '/personas' },
          { title: agent.name },
        ]}
        extra={<StatusBadge status={agent.status} />}
      />

      <Tabs items={tabItems} defaultActiveKey="overview" />
    </div>
  );
}

export default AgentDetailPage;
