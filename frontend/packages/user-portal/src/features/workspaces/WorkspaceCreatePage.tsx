import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Card, Input, Button, Space, Typography, message } from 'antd';
import { useCreateWorkspace } from '@a2tw/api-client';
import { PageHeader } from '@a2tw/design-system';

const { Text } = Typography;
const { TextArea } = Input;

function WorkspaceCreatePage() {
  const navigate = useNavigate();
  const createWorkspace = useCreateWorkspace();

  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [businessScenario, setBusinessScenario] = useState('');

  const handleSubmit = async () => {
    if (!name.trim()) {
      message.error('Workspace name is required');
      return;
    }

    try {
      const ws = await createWorkspace.mutateAsync({
        name: name.trim(),
        description: description.trim() || undefined,
        business_scenario: businessScenario.trim() || undefined,
      });
      message.success('Workspace created successfully');
      navigate(`/workspaces/${ws.id}`);
    } catch {
      message.error('Failed to create workspace');
    }
  };

  return (
    <div>
      <PageHeader
        title="Create Workspace"
        subtitle="Define a new deployment workspace"
        breadcrumbs={[
          { title: 'Home', href: '/' },
          { title: 'Workspaces', href: '/workspaces' },
          { title: 'Create' },
        ]}
      />

      <Card style={{ maxWidth: 640 }}>
        <Space direction="vertical" size="large" style={{ width: '100%' }}>
          <div>
            <Text strong>Name *</Text>
            <Input
              placeholder="Enter workspace name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              style={{ marginTop: 8 }}
            />
          </div>
          <div>
            <Text strong>Description</Text>
            <TextArea
              placeholder="Describe this workspace"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={3}
              style={{ marginTop: 8 }}
            />
          </div>
          <div>
            <Text strong>Business Scenario</Text>
            <TextArea
              placeholder="What business problem does this workspace address?"
              value={businessScenario}
              onChange={(e) => setBusinessScenario(e.target.value)}
              rows={3}
              style={{ marginTop: 8 }}
            />
          </div>
          <Space style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <Button onClick={() => navigate('/workspaces')}>Cancel</Button>
            <Button
              type="primary"
              onClick={handleSubmit}
              loading={createWorkspace.isPending}
            >
              Create Workspace
            </Button>
          </Space>
        </Space>
      </Card>
    </div>
  );
}

export default WorkspaceCreatePage;
