import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Input, Radio, Checkbox, Typography, Descriptions, Space, Spin, message } from 'antd';
import { useCreateMob, useAgents } from '@a2tw/api-client';
import { PageHeader, FormWizard } from '@a2tw/design-system';
import type { WizardStep } from '@a2tw/design-system';

const { Text } = Typography;
const { TextArea } = Input;

function TeamCreatePage() {
  const navigate = useNavigate();
  const createMob = useCreateMob();
  const { data: agentsData, isLoading: agentsLoading } = useAgents();

  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [targetTask, setTargetTask] = useState('');
  const [instructions, setInstructions] = useState('');
  const [topologyType, setTopologyType] = useState('serial_pipeline');
  const [selectedAgentIds, setSelectedAgentIds] = useState<string[]>([]);

  const agents = agentsData?.items ?? [];

  const steps: WizardStep[] = [
    {
      title: 'Basic Info',
      description: 'Name and purpose',
      content: (
        <Space direction="vertical" size="large" style={{ width: '100%' }}>
          <div>
            <Text strong>Team Name *</Text>
            <Input
              placeholder="Enter team name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              style={{ marginTop: 8 }}
            />
          </div>
          <div>
            <Text strong>Description</Text>
            <TextArea
              placeholder="Describe what this team does"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={3}
              style={{ marginTop: 8 }}
            />
          </div>
          <div>
            <Text strong>Target Task *</Text>
            <TextArea
              placeholder="What task should this team accomplish?"
              value={targetTask}
              onChange={(e) => setTargetTask(e.target.value)}
              rows={2}
              style={{ marginTop: 8 }}
            />
          </div>
          <div>
            <Text strong>Instructions</Text>
            <Text type="secondary" style={{ marginLeft: 8, fontSize: 12 }}>
              How should agents in this team collaborate?
            </Text>
            <TextArea
              placeholder="e.g., Agents must pass structured JSON between steps. The reviewer should reject outputs lacking source citations. On failure, retry once then escalate to supervisor."
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
              rows={4}
              style={{ marginTop: 8 }}
            />
          </div>
        </Space>
      ),
      validate: () => {
        if (!name.trim()) {
          message.error('Team name is required');
          return false;
        }
        if (!targetTask.trim()) {
          message.error('Target task is required');
          return false;
        }
        return true;
      },
    },
    {
      title: 'Topology & Agents',
      description: 'Structure and members',
      content: (
        <Space direction="vertical" size="large" style={{ width: '100%' }}>
          <div>
            <Text strong style={{ display: 'block', marginBottom: 12 }}>Topology Type *</Text>
            <Radio.Group
              value={topologyType}
              onChange={(e) => setTopologyType(e.target.value)}
            >
              <Space direction="vertical">
                <Radio value="serial_pipeline">
                  <Text strong>Serial Pipeline</Text>
                  <br />
                  <Text type="secondary">Agents execute one after another in sequence</Text>
                </Radio>
                <Radio value="parallel">
                  <Text strong>Parallel</Text>
                  <br />
                  <Text type="secondary">Agents execute simultaneously</Text>
                </Radio>
                <Radio value="supervisor_executor">
                  <Text strong>Supervisor-Executor</Text>
                  <br />
                  <Text type="secondary">One agent supervises and delegates to others</Text>
                </Radio>
              </Space>
            </Radio.Group>
          </div>
          <div>
            <Text strong style={{ display: 'block', marginBottom: 12 }}>Select Agents</Text>
            {agentsLoading ? (
              <Spin />
            ) : agents.length === 0 ? (
              <Text type="secondary">No agents available. Create agents first.</Text>
            ) : (
              <Checkbox.Group
                value={selectedAgentIds}
                onChange={(vals) => setSelectedAgentIds(vals as string[])}
              >
                <Space direction="vertical">
                  {agents.map((agent) => (
                    <Checkbox key={agent.id} value={agent.id}>
                      <Text strong>{agent.name}</Text>
                      <Text type="secondary" style={{ marginLeft: 8 }}>
                        ({agent.role_type})
                      </Text>
                    </Checkbox>
                  ))}
                </Space>
              </Checkbox.Group>
            )}
          </div>
        </Space>
      ),
    },
    {
      title: 'Review',
      description: 'Confirm details',
      content: (
        <Descriptions column={1} bordered>
          <Descriptions.Item label="Team Name">{name}</Descriptions.Item>
          <Descriptions.Item label="Description">{description || '(none)'}</Descriptions.Item>
          <Descriptions.Item label="Target Task">{targetTask}</Descriptions.Item>
          <Descriptions.Item label="Instructions">{instructions || '(none)'}</Descriptions.Item>
          <Descriptions.Item label="Topology">{topologyType}</Descriptions.Item>
          <Descriptions.Item label="Agents">
            {selectedAgentIds.length === 0
              ? '(none selected)'
              : agents
                  .filter((a) => selectedAgentIds.includes(a.id))
                  .map((a) => a.name)
                  .join(', ')}
          </Descriptions.Item>
        </Descriptions>
      ),
    },
  ];

  const handleFinish = async () => {
    try {
      const mob = await createMob.mutateAsync({
        name: name.trim(),
        description: description.trim() || undefined,
        target_task: targetTask.trim(),
        instructions: instructions.trim() || undefined,
        topology_type: topologyType,
        agent_ids: selectedAgentIds.length > 0 ? selectedAgentIds : undefined,
      });
      message.success('Team created successfully');
      navigate(`/teams/${mob.id}`);
    } catch {
      message.error('Failed to create team');
    }
  };

  return (
    <div>
      <PageHeader
        title="Create Team"
        subtitle="Set up a new multi-agent team"
        breadcrumbs={[
          { title: 'Home', href: '/' },
          { title: 'Teams', href: '/teams' },
          { title: 'Create' },
        ]}
      />
      <FormWizard
        steps={steps}
        onFinish={handleFinish}
        onCancel={() => navigate('/teams')}
        finishLabel="Create Team"
        loading={createMob.isPending}
      />
    </div>
  );
}

export default TeamCreatePage;
