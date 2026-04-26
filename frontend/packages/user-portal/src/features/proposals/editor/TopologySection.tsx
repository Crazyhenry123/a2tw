import React from 'react';
import {
  Button,
  Card,
  Col,
  Form,
  Input,
  Row,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from 'antd';
import { DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import type { AgentBindingV2, TopologyConfigV2, ScanFinding } from '@a2tw/api-client';

const { Text } = Typography;

const TOPOLOGY_OPTIONS: TopologyConfigV2['type'][] = [
  'single',
  'supervisor_executor',
  'serial_pipeline',
  'swarm',
  'graph',
];

const SHOW_CONNECTIONS_FOR: TopologyConfigV2['type'][] = [
  'graph',
  'serial_pipeline',
  'swarm',
  'supervisor_executor',
];

interface Props {
  topology: TopologyConfigV2;
  agents: AgentBindingV2[];
  onChange: (next: TopologyConfigV2) => void;
  findings?: ScanFinding[];
  registerField?: (path: string, el: HTMLElement | null) => void;
}

export function TopologySection({ topology, agents, onChange, findings = [], registerField }: Props) {
  const agentNames = agents.map((a) => a.name).filter(Boolean);
  const agentOptions = agentNames.map((n) => ({ value: n, label: n }));

  const pathFindings = (sub: string) =>
    findings.filter((f) => f.path.replace(/^\$\.?/, '') === `topology.${sub}`);

  const statusFor = (sub: string): 'error' | 'warning' | undefined => {
    const fs = pathFindings(sub);
    if (fs.some((f) => f.severity === 'critical')) return 'error';
    if (fs.some((f) => f.severity === 'warn')) return 'warning';
    return undefined;
  };

  const helpFor = (sub: string) => {
    const fs = pathFindings(sub);
    if (fs.length === 0) return undefined;
    return (
      <span style={{ color: fs.some((f) => f.severity === 'critical') ? '#cf1322' : '#d48806' }}>
        {fs.map((f) => f.message).join(' • ')}
      </span>
    );
  };

  const showConnections = SHOW_CONNECTIONS_FOR.includes(topology.type);

  const addConnection = () => {
    onChange({
      ...topology,
      connections: [
        ...topology.connections,
        { from: agentNames[0] ?? '', to: agentNames[1] ?? agentNames[0] ?? '', condition: '' },
      ],
    });
  };

  const updateConnection = (index: number, patch: Partial<TopologyConfigV2['connections'][0]>) => {
    const next = topology.connections.map((c, i) => (i === index ? { ...c, ...patch } : c));
    onChange({ ...topology, connections: next });
  };

  const removeConnection = (index: number) => {
    onChange({
      ...topology,
      connections: topology.connections.filter((_, i) => i !== index),
    });
  };

  return (
    <Card
      size="small"
      title={
        <Space>
          <span>Topology</span>
          <Tag color="blue">{topology.type}</Tag>
        </Space>
      }
    >
      <div ref={(el) => registerField?.('topology', el)} data-topology-path="topology">
        <Row gutter={12}>
          <Col span={12}>
            <Form.Item label="Type" validateStatus={statusFor('type')} help={helpFor('type')}>
              <Select
                value={topology.type}
                options={TOPOLOGY_OPTIONS.map((t) => ({ value: t, label: t }))}
                onChange={(type) => onChange({ ...topology, type })}
                data-testid="topology-type"
              />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item
              label="Entry agent"
              validateStatus={statusFor('entry_agent')}
              help={helpFor('entry_agent')}
            >
              <Select
                value={topology.entry_agent || undefined}
                options={agentOptions}
                onChange={(entry_agent) => onChange({ ...topology, entry_agent })}
                placeholder="Select entry agent"
                allowClear
                data-testid="topology-entry"
              />
            </Form.Item>
          </Col>
        </Row>

        {showConnections && (
          <>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
              <Text strong>Connections</Text>
              <Button size="small" icon={<PlusOutlined />} onClick={addConnection} data-testid="topology-add-conn">
                Add
              </Button>
            </div>
            {topology.connections.length === 0 ? (
              <Text type="secondary">No connections defined.</Text>
            ) : (
              <Table
                size="small"
                rowKey={(_record, i) => `conn-${i ?? 0}`}
                pagination={false}
                dataSource={topology.connections}
                columns={[
                  {
                    title: 'From',
                    dataIndex: 'from',
                    render: (_: any, __: unknown, i: number) => (
                      <Select
                        value={topology.connections[i].from || undefined}
                        options={agentOptions}
                        onChange={(from) => updateConnection(i, { from })}
                        style={{ minWidth: 160 }}
                        data-testid={`conn-from-${i}`}
                      />
                    ),
                  },
                  {
                    title: 'To',
                    dataIndex: 'to',
                    render: (_: any, __: unknown, i: number) => (
                      <Select
                        value={topology.connections[i].to || undefined}
                        options={agentOptions}
                        onChange={(to) => updateConnection(i, { to })}
                        style={{ minWidth: 160 }}
                        data-testid={`conn-to-${i}`}
                      />
                    ),
                  },
                  {
                    title: 'Condition',
                    dataIndex: 'condition',
                    render: (_: any, __: unknown, i: number) => (
                      <Input
                        value={topology.connections[i].condition || ''}
                        onChange={(e) => updateConnection(i, { condition: e.target.value })}
                        placeholder="optional guard expression"
                        data-testid={`conn-cond-${i}`}
                      />
                    ),
                  },
                  {
                    title: '',
                    width: 40,
                    render: (_: any, __: unknown, i: number) => (
                      <Button
                        type="text"
                        danger
                        icon={<DeleteOutlined />}
                        size="small"
                        onClick={() => removeConnection(i)}
                        data-testid={`conn-del-${i}`}
                      />
                    ),
                  },
                ]}
              />
            )}
          </>
        )}
      </div>
    </Card>
  );
}

export default TopologySection;
