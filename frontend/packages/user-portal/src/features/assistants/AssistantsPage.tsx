import React from 'react';
import { Button, Card, Col, Row, Space, Typography } from 'antd';
import { PlusOutlined, RobotOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { PageHeader, StatusBadge, EmptyState } from '@a2tw/design-system';
import { useAgents } from '@a2tw/api-client';

const { Text, Paragraph } = Typography;

function AssistantsPage() {
  const navigate = useNavigate();
  const { data, isLoading } = useAgents();

  const agents = data?.items ?? [];

  return (
    <div>
      <PageHeader
        title="Personas"
        subtitle="Manage your AI personas and their configurations"
        extra={
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => navigate('/personas/new')}
          >
            Create Persona
          </Button>
        }
      />

      {agents.length === 0 && !isLoading ? (
        <EmptyState
          icon={<RobotOutlined style={{ fontSize: 48, color: '#8c8c8c' }} />}
          title="No personas yet"
          description="Create your first AI persona to start automating tasks. Choose from templates or build a custom one."
          actionLabel="Create Persona"
          onAction={() => navigate('/personas/new')}
        />
      ) : (
        <Row gutter={[16, 16]}>
          {agents.map((agent) => (
            <Col xs={24} sm={12} lg={8} xl={6} key={agent.id}>
              <Card
                hoverable
                onClick={() => navigate(`/personas/${agent.id}`)}
                loading={isLoading}
                styles={{ body: { padding: 20 } }}
              >
                <Space
                  direction="vertical"
                  size={8}
                  style={{ width: '100%' }}
                >
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'flex-start',
                    }}
                  >
                    <Typography.Title
                      level={5}
                      style={{ margin: 0, flex: 1 }}
                      ellipsis
                    >
                      {agent.name}
                    </Typography.Title>
                    <StatusBadge status={agent.status} />
                  </div>

                  <div>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      Role
                    </Text>
                    <br />
                    <Text>{agent.role_type}</Text>
                  </div>

                  <div>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      Model
                    </Text>
                    <br />
                    <Text code style={{ fontSize: 12 }}>
                      {agent.model_id}
                    </Text>
                  </div>

                  {agent.description && (
                    <Paragraph
                      type="secondary"
                      ellipsis={{ rows: 2 }}
                      style={{ margin: 0, fontSize: 13 }}
                    >
                      {agent.description}
                    </Paragraph>
                  )}

                  <div>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      Skills:{' '}
                    </Text>
                    <Text>{agent.skills?.length ?? 0}</Text>
                    {agent.skills?.length > 0 && (
                      <div style={{ marginTop: 4 }}>
                        {agent.skills.slice(0, 3).map((s) => (
                          <span key={s.skill_id} style={{ display: 'inline-block', fontSize: 11, background: '#f0f5ff', color: '#1B65F1', borderRadius: 4, padding: '1px 6px', marginRight: 4, marginBottom: 2 }}>
                            {s.name}
                          </span>
                        ))}
                        {agent.skills.length > 3 && (
                          <span style={{ fontSize: 11, color: '#9ca3af' }}>+{agent.skills.length - 3}</span>
                        )}
                      </div>
                    )}
                  </div>
                </Space>
              </Card>
            </Col>
          ))}
        </Row>
      )}
    </div>
  );
}

export default AssistantsPage;
