import React from 'react';
import {
  Button,
  Card,
  Col,
  Collapse,
  Form,
  Input,
  InputNumber,
  Row,
  Select,
  Space,
  Tag,
  Typography,
} from 'antd';
import { DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import type { AgentBindingV2, ScanFinding } from '@a2tw/api-client';
import { WorkspaceResourcePicker } from './WorkspaceResourcePicker';

const { Text } = Typography;
const { TextArea } = Input;

const ROLE_OPTIONS: AgentBindingV2['role'][] = [
  'supervisor',
  'executor',
  'pipeline_stage',
  'specialist',
];

// Common Bedrock model IDs (keep small and edit-friendly)
const DEFAULT_MODEL_OPTIONS = [
  'anthropic.claude-sonnet-4-20250514-v1:0',
  'anthropic.claude-sonnet-4-5-v2:0',
  'anthropic.claude-opus-4-1-v1:0',
  'anthropic.claude-haiku-4-5-v1:0',
  'amazon.nova-pro-v1:0',
  'amazon.nova-lite-v1:0',
];

interface Props {
  workspaceId: string;
  agents: AgentBindingV2[];
  onChange: (next: AgentBindingV2[]) => void;
  findings?: ScanFinding[];
  registerField?: (path: string, el: HTMLElement | null) => void;
}

function fieldFindings(findings: ScanFinding[] = [], pathPrefix: string) {
  return findings.filter((f) => {
    const p = f.path.replace(/^\$\.?/, '');
    return p === pathPrefix || p.startsWith(pathPrefix + '.');
  });
}

export function AgentsFormSection({
  workspaceId,
  agents,
  onChange,
  findings = [],
  registerField,
}: Props) {
  const updateAgent = (index: number, patch: Partial<AgentBindingV2>) => {
    const next = agents.map((a, i) => (i === index ? { ...a, ...patch } : a));
    onChange(next);
  };

  const addAgent = () => {
    const newAgent: AgentBindingV2 = {
      name: `agent_${agents.length + 1}`,
      role: 'specialist',
      system_prompt: '',
      model_id: DEFAULT_MODEL_OPTIONS[0],
      skills: [],
      mcp_servers: [],
      knowledge_bases: [],
      data_sources: [],
      guardrails: [],
      memory_config: { scope: 'session' },
      tools: [],
    };
    onChange([...agents, newAgent]);
  };

  const removeAgent = (index: number) => {
    onChange(agents.filter((_, i) => i !== index));
  };

  return (
    <Card
      title={
        <Space>
          <span>Agents</span>
          <Tag>{agents.length}</Tag>
        </Space>
      }
      size="small"
      extra={
        <Button
          type="primary"
          size="small"
          icon={<PlusOutlined />}
          onClick={addAgent}
          data-testid="agents-add"
        >
          Add agent
        </Button>
      }
    >
      {agents.length === 0 ? (
        <Text type="secondary">No agents yet. Click “Add agent” to begin.</Text>
      ) : (
        <Collapse
          accordion={false}
          defaultActiveKey={agents.map((_, i) => String(i))}
          items={agents.map((agent, i) => {
            const agentPath = `agents[${i}]`;
            const agentFindings = fieldFindings(findings, agentPath);
            const critical = agentFindings.filter((f) => f.severity === 'critical').length;
            const warn = agentFindings.filter((f) => f.severity === 'warn').length;
            return {
              key: String(i),
              label: (
                <Space>
                  <Text strong>{agent.name || `agent ${i + 1}`}</Text>
                  <Tag color="blue">{agent.role}</Tag>
                  {critical > 0 && <Tag color="red">{critical} critical</Tag>}
                  {warn > 0 && <Tag color="orange">{warn} warn</Tag>}
                </Space>
              ),
              extra: (
                <Button
                  size="small"
                  danger
                  type="text"
                  icon={<DeleteOutlined />}
                  aria-label={`Remove agent ${agent.name || `#${i + 1}`}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    removeAgent(i);
                  }}
                  data-testid={`agent-remove-${i}`}
                />
              ),
              children: (
                <AgentCard
                  index={i}
                  agent={agent}
                  workspaceId={workspaceId}
                  onChange={(patch) => updateAgent(i, patch)}
                  findings={agentFindings}
                  registerField={registerField}
                />
              ),
            };
          })}
        />
      )}
    </Card>
  );
}

function AgentCard({
  index,
  agent,
  workspaceId,
  onChange,
  findings,
  registerField,
}: {
  index: number;
  agent: AgentBindingV2;
  workspaceId: string;
  onChange: (patch: Partial<AgentBindingV2>) => void;
  findings: ScanFinding[];
  registerField?: (path: string, el: HTMLElement | null) => void;
}) {
  const agentPath = `agents[${index}]`;
  const byPath = (sub: string) => findings.filter((f) => f.path.replace(/^\$\.?/, '') === `${agentPath}.${sub}`);
  const helpFor = (sub: string) => {
    const fs = byPath(sub);
    if (fs.length === 0) return undefined;
    return (
      <span style={{ color: fs.some((f) => f.severity === 'critical') ? '#cf1322' : '#d48806' }}>
        {fs.map((f) => f.message).join(' • ')}
      </span>
    );
  };
  const statusFor = (sub: string): 'error' | 'warning' | undefined => {
    const fs = byPath(sub);
    if (fs.some((f) => f.severity === 'critical')) return 'error';
    if (fs.some((f) => f.severity === 'warn')) return 'warning';
    return undefined;
  };

  return (
    <div ref={(el) => registerField?.(agentPath, el)} data-agent-path={agentPath}>
      <Row gutter={12}>
        <Col span={12}>
          <Form.Item label="Name" validateStatus={statusFor('name')} help={helpFor('name')}>
            <Input
              value={agent.name}
              onChange={(e) => onChange({ name: e.target.value })}
              data-testid={`agent-name-${index}`}
            />
          </Form.Item>
        </Col>
        <Col span={12}>
          <Form.Item label="Role" validateStatus={statusFor('role')} help={helpFor('role')}>
            <Select
              value={agent.role}
              options={ROLE_OPTIONS.map((r) => ({ value: r, label: r }))}
              onChange={(role) => onChange({ role })}
              data-testid={`agent-role-${index}`}
            />
          </Form.Item>
        </Col>
      </Row>

      <Form.Item label="Model ID" validateStatus={statusFor('model_id')} help={helpFor('model_id')}>
        <Select
          value={agent.model_id}
          options={DEFAULT_MODEL_OPTIONS.map((m) => ({ value: m, label: m }))}
          onChange={(model_id) => onChange({ model_id })}
          showSearch
          allowClear={false}
          data-testid={`agent-model-${index}`}
        />
      </Form.Item>

      <Form.Item
        label="System prompt"
        validateStatus={statusFor('system_prompt')}
        help={helpFor('system_prompt')}
      >
        <TextArea
          value={agent.system_prompt}
          onChange={(e) => onChange({ system_prompt: e.target.value })}
          autoSize={{ minRows: 3, maxRows: 10 }}
          placeholder="You are a…"
          data-testid={`agent-prompt-${index}`}
        />
      </Form.Item>

      <Row gutter={12}>
        <Col span={12}>
          <Form.Item label="Skills" validateStatus={statusFor('skills')} help={helpFor('skills')}>
            <WorkspaceResourcePicker
              resource_type="skill"
              workspace_id={workspaceId}
              value={agent.skills}
              onChange={(skills) => onChange({ skills })}
            />
          </Form.Item>
        </Col>
        <Col span={12}>
          <Form.Item
            label="MCP servers"
            validateStatus={statusFor('mcp_servers')}
            help={helpFor('mcp_servers')}
          >
            <WorkspaceResourcePicker
              resource_type="mcp"
              workspace_id={workspaceId}
              value={agent.mcp_servers}
              onChange={(mcp_servers) => onChange({ mcp_servers })}
            />
          </Form.Item>
        </Col>
      </Row>

      <Row gutter={12}>
        <Col span={12}>
          <Form.Item
            label="Knowledge bases"
            validateStatus={statusFor('knowledge_bases')}
            help={helpFor('knowledge_bases')}
          >
            <WorkspaceResourcePicker
              resource_type="kb"
              workspace_id={workspaceId}
              value={agent.knowledge_bases}
              onChange={(knowledge_bases) => onChange({ knowledge_bases })}
            />
          </Form.Item>
        </Col>
        <Col span={12}>
          <Form.Item
            label="Data sources"
            validateStatus={statusFor('data_sources')}
            help={helpFor('data_sources')}
          >
            <WorkspaceResourcePicker
              resource_type="data_source"
              workspace_id={workspaceId}
              value={agent.data_sources}
              onChange={(data_sources) => onChange({ data_sources })}
            />
          </Form.Item>
        </Col>
      </Row>

      <Form.Item
        label="Guardrails"
        validateStatus={statusFor('guardrails')}
        help={helpFor('guardrails')}
      >
        <WorkspaceResourcePicker
          resource_type="guardrail"
          workspace_id={workspaceId}
          value={agent.guardrails}
          onChange={(guardrails) => onChange({ guardrails })}
        />
      </Form.Item>

      <Row gutter={12}>
        <Col span={12}>
          <Form.Item label="Memory scope">
            <Select
              value={agent.memory_config?.scope ?? 'session'}
              options={[
                { value: 'session', label: 'session' },
                { value: 'long_term', label: 'long_term' },
              ]}
              onChange={(scope) =>
                onChange({ memory_config: { ...agent.memory_config, scope } })
              }
            />
          </Form.Item>
        </Col>
        <Col span={12}>
          <Form.Item label="Memory TTL (days)">
            <InputNumber
              min={0}
              max={365}
              value={agent.memory_config?.ttl_days ?? 0}
              onChange={(ttl_days) =>
                onChange({
                  memory_config: { ...agent.memory_config, ttl_days: ttl_days ?? 0 },
                })
              }
              style={{ width: '100%' }}
            />
          </Form.Item>
        </Col>
      </Row>
    </div>
  );
}

export default AgentsFormSection;
