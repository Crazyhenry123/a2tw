import React from 'react';
import { useNavigate } from 'react-router-dom';
import { Row, Col, Card, Typography, Button, Spin } from 'antd';
import { PlusOutlined, AppstoreOutlined } from '@ant-design/icons';
import { useWorkspaces } from '@a2tw/api-client';
import { PageHeader, StatusBadge, EmptyState } from '@a2tw/design-system';

const { Text } = Typography;

function WorkspacesPage() {
  const navigate = useNavigate();
  const { data, isLoading } = useWorkspaces();

  if (isLoading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', padding: 64 }}>
        <Spin size="large" />
      </div>
    );
  }

  const workspaces = data?.items ?? [];

  return (
    <div>
      <PageHeader
        title="Workspaces"
        subtitle="Manage your deployment workspaces"
        breadcrumbs={[{ title: 'Home', href: '/' }, { title: 'Workspaces' }]}
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={() => navigate('/workspaces/new')}>
            Create Workspace
          </Button>
        }
      />

      {workspaces.length === 0 ? (
        <EmptyState
          icon={<AppstoreOutlined style={{ fontSize: 48 }} />}
          title="No workspaces yet"
          description="Create a workspace to define a business scenario and assign teams to it."
          actionLabel="Create Workspace"
          onAction={() => navigate('/workspaces/new')}
        />
      ) : (
        <Row gutter={[16, 16]}>
          {workspaces.map((ws) => (
            <Col xs={24} sm={12} lg={8} key={ws.id}>
              <Card
                hoverable
                onClick={() => navigate(`/workspaces/${ws.id}`)}
                style={{ height: '100%' }}
              >
                <Card.Meta
                  title={ws.name}
                  description={
                    <div style={{ marginTop: 8 }}>
                      <div style={{ marginBottom: 8 }}>
                        <Text type="secondary">Scenario: </Text>
                        <Text>{ws.business_scenario || '(not set)'}</Text>
                      </div>
                      <div style={{ marginBottom: 8 }}>
                        <Text type="secondary">Teams: </Text>
                        <Text>{ws.mob_ids?.length ?? 0}</Text>
                      </div>
                      <StatusBadge status={ws.status} />
                    </div>
                  }
                />
              </Card>
            </Col>
          ))}
        </Row>
      )}
    </div>
  );
}

export default WorkspacesPage;
