import React, { useState } from 'react';
import {
  Card,
  Col,
  Descriptions,
  Form,
  Input,
  Row,
  Select,
  Space,
  Tag,
  Typography,
  message,
} from 'antd';
import { CheckCircleOutlined, FileAddOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { FormWizard, PageHeader } from '@a2tw/design-system';
import type { WizardStep } from '@a2tw/design-system';
import {
  useAgentTemplates,
  useCreateAgentFromTemplate,
  useCreateAgent,
  useBedrockModels,
} from '@a2tw/api-client';

const { Text, Paragraph } = Typography;
const { TextArea } = Input;

function AgentCreatePage() {
  const navigate = useNavigate();
  const [form] = Form.useForm();
  const [selectedTemplate, setSelectedTemplate] = useState<string | null>(null);

  const { data: templatesData } = useAgentTemplates();
  const { data: modelsData } = useBedrockModels();
  const createFromTemplate = useCreateAgentFromTemplate();
  const createAgent = useCreateAgent();

  const templates = templatesData?.templates ?? [];
  const models = modelsData?.models ?? [];

  const chosenTemplate = templates.find((t) => t.id === selectedTemplate);

  const handleFinish = async () => {
    try {
      const values = form.getFieldsValue(true);
      let agent;

      if (selectedTemplate && selectedTemplate !== '__custom__') {
        agent = await createFromTemplate.mutateAsync({
          template_id: selectedTemplate,
          name: values.name,
          customizations: {
            description: values.description,
            model_id: values.model_id,
            system_prompt: values.system_prompt,
          },
        });
      } else {
        agent = await createAgent.mutateAsync({
          name: values.name,
          description: values.description,
          role_type: values.role_type || 'general',
          model_id: values.model_id,
          system_prompt: values.system_prompt,
        });
      }

      message.success('Persona created successfully');
      navigate(`/personas/${agent.id}`);
    } catch (err: any) {
      message.error(err?.message || 'Failed to create persona');
    }
  };

  const steps: WizardStep[] = [
    {
      title: 'Choose Template',
      description: 'Start from a template or go custom',
      content: (
        <div>
          <Paragraph type="secondary" style={{ marginBottom: 16 }}>
            Select a template to pre-configure your assistant, or start from
            scratch with a custom setup.
          </Paragraph>
          <Row gutter={[16, 16]}>
            {/* Custom option */}
            <Col xs={24} sm={12} md={8}>
              <Card
                hoverable
                onClick={() => setSelectedTemplate('__custom__')}
                style={{
                  borderColor:
                    selectedTemplate === '__custom__' ? '#1677ff' : undefined,
                  cursor: 'pointer',
                }}
                styles={{
                  body: { textAlign: 'center', padding: 24 },
                }}
              >
                <FileAddOutlined
                  style={{ fontSize: 32, color: '#1677ff', marginBottom: 8 }}
                />
                <Typography.Title level={5} style={{ margin: '8px 0 4px' }}>
                  Custom
                </Typography.Title>
                <Text type="secondary">Build from scratch</Text>
                {selectedTemplate === '__custom__' && (
                  <div style={{ marginTop: 8 }}>
                    <CheckCircleOutlined style={{ color: '#1677ff' }} />
                  </div>
                )}
              </Card>
            </Col>

            {/* Template options */}
            {templates.map((tmpl) => (
              <Col xs={24} sm={12} md={8} key={tmpl.id}>
                <Card
                  hoverable
                  onClick={() => {
                    setSelectedTemplate(tmpl.id);
                    form.setFieldsValue({
                      role_type: tmpl.role_type,
                      model_id: tmpl.default_model,
                      system_prompt: tmpl.default_system_prompt,
                    });
                  }}
                  style={{
                    borderColor:
                      selectedTemplate === tmpl.id ? '#1677ff' : undefined,
                    cursor: 'pointer',
                  }}
                >
                  <Typography.Title level={5} style={{ margin: '0 0 4px' }}>
                    {tmpl.name}
                  </Typography.Title>
                  <Tag>{tmpl.role_type}</Tag>
                  <Paragraph
                    type="secondary"
                    ellipsis={{ rows: 2 }}
                    style={{ margin: '8px 0 0' }}
                  >
                    Model: {tmpl.default_model}
                  </Paragraph>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {tmpl.recommended_skills.length} recommended skill
                    {tmpl.recommended_skills.length !== 1 ? 's' : ''}
                  </Text>
                  {selectedTemplate === tmpl.id && (
                    <div style={{ marginTop: 8 }}>
                      <CheckCircleOutlined style={{ color: '#1677ff' }} />
                    </div>
                  )}
                </Card>
              </Col>
            ))}
          </Row>
        </div>
      ),
      validate: () => {
        if (!selectedTemplate) {
          message.warning('Please select a template or choose Custom');
          return false;
        }
        return true;
      },
    },
    {
      title: 'Customize',
      description: 'Configure your assistant',
      content: (
        <Form
          form={form}
          layout="vertical"
          initialValues={{
            role_type: chosenTemplate?.role_type || 'general',
            model_id: chosenTemplate?.default_model || '',
            system_prompt: chosenTemplate?.default_system_prompt || '',
          }}
        >
          <Row gutter={24}>
            <Col xs={24} md={12}>
              <Form.Item
                name="name"
                label="Assistant Name"
                rules={[
                  { required: true, message: 'Please enter a name' },
                  { max: 100, message: 'Name must be 100 characters or less' },
                ]}
              >
                <Input placeholder="e.g. Code Reviewer" />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item
                name="model_id"
                label="Model"
                rules={[{ required: true, message: 'Please select a model' }]}
              >
                <Select
                  showSearch
                  placeholder="Select a Bedrock model"
                  optionFilterProp="label"
                  options={models.map((m) => ({
                    value: m.model_id,
                    label: `${m.model_name} (${m.provider})`,
                  }))}
                />
              </Form.Item>
            </Col>
          </Row>

          <Form.Item name="description" label="Description">
            <Input placeholder="What does this assistant do?" />
          </Form.Item>

          {selectedTemplate === '__custom__' && (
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
          )}

          <Form.Item name="system_prompt" label="System Prompt">
            <TextArea
              rows={6}
              placeholder="Instructions for the assistant's behavior..."
            />
          </Form.Item>
        </Form>
      ),
      validate: async () => {
        try {
          await form.validateFields(['name', 'model_id']);
          return true;
        } catch {
          return false;
        }
      },
    },
    {
      title: 'Review',
      description: 'Confirm and create',
      content: (
        <div>
          <Paragraph type="secondary" style={{ marginBottom: 16 }}>
            Review the configuration for your new assistant.
          </Paragraph>
          <Descriptions bordered column={1} size="middle">
            <Descriptions.Item label="Template">
              {selectedTemplate === '__custom__'
                ? 'Custom'
                : chosenTemplate?.name ?? '-'}
            </Descriptions.Item>
            <Descriptions.Item label="Name">
              {form.getFieldValue('name') || '-'}
            </Descriptions.Item>
            <Descriptions.Item label="Description">
              {form.getFieldValue('description') || '-'}
            </Descriptions.Item>
            <Descriptions.Item label="Model">
              {form.getFieldValue('model_id') || '-'}
            </Descriptions.Item>
            <Descriptions.Item label="Role Type">
              {selectedTemplate !== '__custom__'
                ? chosenTemplate?.role_type
                : form.getFieldValue('role_type') || 'general'}
            </Descriptions.Item>
            <Descriptions.Item label="System Prompt">
              <Paragraph
                ellipsis={{ rows: 3, expandable: true, symbol: 'more' }}
                style={{ margin: 0 }}
              >
                {form.getFieldValue('system_prompt') || '(none)'}
              </Paragraph>
            </Descriptions.Item>
            {chosenTemplate && selectedTemplate !== '__custom__' && (
              <Descriptions.Item label="Recommended Skills">
                <Space size={4} wrap>
                  {chosenTemplate.recommended_skills.map((s) => (
                    <Tag key={s}>{s}</Tag>
                  ))}
                </Space>
              </Descriptions.Item>
            )}
          </Descriptions>
        </div>
      ),
    },
  ];

  return (
    <div>
      <PageHeader
        title="Create Persona"
        subtitle="Set up a new AI persona from a template or custom configuration"
        breadcrumbs={[
          { title: 'Personas', href: '/personas' },
          { title: 'Create' },
        ]}
      />

      <FormWizard
        steps={steps}
        onFinish={handleFinish}
        onCancel={() => navigate('/personas')}
        finishLabel="Create Persona"
        loading={createFromTemplate.isPending || createAgent.isPending}
      />
    </div>
  );
}

export default AgentCreatePage;
