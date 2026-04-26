import React from 'react';
import { useNavigate } from 'react-router-dom';
import { Row, Col, Card, Typography, Button, Spin, Popconfirm, message } from 'antd';
import { PlusOutlined, TeamOutlined, DeleteOutlined } from '@ant-design/icons';
import { useMobs, useDeleteMob } from '@a2tw/api-client';
import { PageHeader, StatusBadge, EmptyState } from '@a2tw/design-system';

const { Text } = Typography;

function MOBsPage() {
  const navigate = useNavigate();
  const { data, isLoading } = useMobs();
  const deleteMob = useDeleteMob();

  if (isLoading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', padding: 64 }}>
        <Spin size="large" />
      </div>
    );
  }

  const teams = data?.items ?? [];

  return (
    <div>
      <PageHeader
        title="MOBs"
        subtitle="Manage your multi-agent teams (MOBs)"
        breadcrumbs={[{ title: 'Home', href: '/' }, { title: 'Teams' }]}
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={() => navigate('/teams/new')}>
            Create Team
          </Button>
        }
      />

      {teams.length === 0 ? (
        <EmptyState
          icon={<TeamOutlined style={{ fontSize: 48 }} />}
          title="No teams yet"
          description="Create your first multi-agent team to orchestrate agents working together."
          actionLabel="Create Team"
          onAction={() => navigate('/teams/new')}
        />
      ) : (
        <Row gutter={[16, 16]}>
          {teams.map((mob) => (
            <Col xs={24} sm={12} lg={8} key={mob.id}>
              <Card
                hoverable
                onClick={() => navigate(`/teams/${mob.id}`)}
                style={{ height: '100%', position: 'relative' }}
              >
                <Popconfirm
                  title="Delete this team?"
                  description="All members and MCP server assignments will be removed."
                  onConfirm={async (e) => {
                    e?.stopPropagation();
                    await deleteMob.mutateAsync(mob.id);
                    message.success('Team deleted');
                  }}
                  onCancel={(e) => e?.stopPropagation()}
                  okText="Delete"
                  okButtonProps={{ danger: true }}
                >
                  <Button
                    type="text"
                    danger
                    size="small"
                    icon={<DeleteOutlined />}
                    onClick={(e) => e.stopPropagation()}
                    style={{ position: 'absolute', top: 8, right: 8, zIndex: 1 }}
                  />
                </Popconfirm>
                <Card.Meta
                  title={mob.name}
                  description={
                    <div style={{ marginTop: 8 }}>
                      <div style={{ marginBottom: 8 }}>
                        <Text type="secondary">Topology: </Text>
                        <Text>{mob.topology_type}</Text>
                      </div>
                      <div style={{ marginBottom: 8 }}>
                        <Text type="secondary">Members: </Text>
                        <Text>{mob.members?.length ?? 0}</Text>
                      </div>
                      <StatusBadge status={mob.status} />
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

export default MOBsPage;
