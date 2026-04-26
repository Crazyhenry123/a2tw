import React from 'react';
import { useNavigate } from 'react-router-dom';
import { Row, Col, Card, Statistic, List, Spin, Typography } from 'antd';
import {
  RobotOutlined,
  TeamOutlined,
  AppstoreOutlined,
  DollarOutlined,
  BellOutlined,
} from '@ant-design/icons';
import {
  useAgents,
  useWorkspaces,
  useMobs,
  useCostSummary,
  useUnreadCount,
} from '@a2tw/api-client';
import { PageHeader, StatusBadge, EmptyState } from '@a2tw/design-system';

const { Text } = Typography;

function DashboardPage() {
  const navigate = useNavigate();
  const { data: agentsData, isLoading: agentsLoading } = useAgents({ limit: 5 });
  const { data: mobsData, isLoading: mobsLoading } = useMobs({ limit: 5 });
  const { data: workspacesData, isLoading: workspacesLoading } = useWorkspaces({ limit: 5 });
  const { data: costData, isLoading: costLoading } = useCostSummary();
  const { data: unreadData } = useUnreadCount();

  const isLoading = agentsLoading || mobsLoading || workspacesLoading || costLoading;

  if (isLoading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', padding: 80 }}>
        <Spin size="large" />
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="Dashboard"
        subtitle="Overview of your Agent2TheWorld resources"
        extra={
          unreadData && unreadData.unread_count > 0 ? (
            <Card
              size="small"
              hoverable
              onClick={() => navigate('/notifications')}
              style={{ cursor: 'pointer' }}
            >
              <BellOutlined style={{ marginRight: 8 }} />
              {unreadData.unread_count} unread notification{unreadData.unread_count > 1 ? 's' : ''}
            </Card>
          ) : null
        }
      />

      {/* Overview Statistics */}
      <Row gutter={[16, 16]} style={{ marginBottom: 24 }}>
        <Col xs={24} sm={12} lg={6}>
          <Card hoverable onClick={() => navigate('/personas')}>
            <Statistic
              title="Total Agents"
              value={agentsData?.total ?? 0}
              prefix={<RobotOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card hoverable onClick={() => navigate('/teams')}>
            <Statistic
              title="Total MOBs"
              value={mobsData?.total ?? 0}
              prefix={<TeamOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card hoverable onClick={() => navigate('/workspaces')}>
            <Statistic
              title="Total Workspaces"
              value={workspacesData?.total ?? 0}
              prefix={<AppstoreOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card hoverable onClick={() => navigate('/costs')}>
            <Statistic
              title="Monthly Cost"
              value={costData?.total_cost_usd ?? 0}
              prefix={<DollarOutlined />}
              precision={2}
              suffix="USD"
            />
          </Card>
        </Col>
      </Row>

      {/* Recent Resources */}
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={8}>
          <Card
            title="Recent Agents"
            extra={<a onClick={() => navigate('/personas')}>View all</a>}
          >
            {agentsData?.items?.length ? (
              <List
                dataSource={agentsData.items}
                renderItem={(agent) => (
                  <List.Item
                    style={{ cursor: 'pointer' }}
                    onClick={() => navigate(`/personas/${agent.id}`)}
                  >
                    <List.Item.Meta
                      avatar={<RobotOutlined style={{ fontSize: 20 }} />}
                      title={agent.name}
                      description={
                        <Text type="secondary" ellipsis>
                          {agent.role_type}
                        </Text>
                      }
                    />
                    <StatusBadge status={agent.status} />
                  </List.Item>
                )}
              />
            ) : (
              <EmptyState
                title="No agents yet"
                description="Create your first AI agent to get started"
                actionLabel="Create Agent"
                onAction={() => navigate('/personas/new')}
              />
            )}
          </Card>
        </Col>

        <Col xs={24} lg={8}>
          <Card
            title="Recent MOBs"
            extra={<a onClick={() => navigate('/teams')}>View all</a>}
          >
            {mobsData?.items?.length ? (
              <List
                dataSource={mobsData.items}
                renderItem={(mob) => (
                  <List.Item
                    style={{ cursor: 'pointer' }}
                    onClick={() => navigate(`/teams/${mob.id}`)}
                  >
                    <List.Item.Meta
                      avatar={<TeamOutlined style={{ fontSize: 20 }} />}
                      title={mob.name}
                      description={
                        <Text type="secondary" ellipsis>
                          {mob.topology_type} &middot; {mob.members.length} member{mob.members.length !== 1 ? 's' : ''}
                        </Text>
                      }
                    />
                    <StatusBadge status={mob.status} />
                  </List.Item>
                )}
              />
            ) : (
              <EmptyState
                title="No MOBs yet"
                description="Group agents into MOBs for collaborative tasks"
                actionLabel="Create MOB"
                onAction={() => navigate('/teams/new')}
              />
            )}
          </Card>
        </Col>

        <Col xs={24} lg={8}>
          <Card
            title="Recent Workspaces"
            extra={<a onClick={() => navigate('/workspaces')}>View all</a>}
          >
            {workspacesData?.items?.length ? (
              <List
                dataSource={workspacesData.items}
                renderItem={(ws) => (
                  <List.Item
                    style={{ cursor: 'pointer' }}
                    onClick={() => navigate(`/workspaces/${ws.id}`)}
                  >
                    <List.Item.Meta
                      avatar={<AppstoreOutlined style={{ fontSize: 20 }} />}
                      title={ws.name}
                      description={
                        <Text type="secondary" ellipsis>
                          {ws.business_scenario || 'No scenario set'}
                        </Text>
                      }
                    />
                    <StatusBadge status={ws.status} />
                  </List.Item>
                )}
              />
            ) : (
              <EmptyState
                title="No workspaces yet"
                description="Create a workspace to orchestrate your agents"
                actionLabel="Create Workspace"
                onAction={() => navigate('/workspaces/new')}
              />
            )}
          </Card>
        </Col>
      </Row>
    </div>
  );
}

export default DashboardPage;
