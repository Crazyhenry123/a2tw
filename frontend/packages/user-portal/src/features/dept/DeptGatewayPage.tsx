import React from 'react';
import {
  Card, Descriptions, Tag, Typography, Spin, Empty, Space, Alert, List, Button,
} from 'antd';
import {
  ApiOutlined, SafetyCertificateOutlined, ToolOutlined, ReloadOutlined,
} from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { apiClient } from '@a2tw/api-client';
import { useQuery } from '@tanstack/react-query';

const { Text } = Typography;

// Read-only view of the department's shared AgentCore gateway and the
// MCP / skill / tool surface attached to it. Authoring (add / submit /
// publish / remove) is intentionally not exposed here — those endpoints
// remain available on the backend (dept_tools router) for programmatic
// use and for the approval workflow in Global Admin.

interface GatewayResponse {
  department: string;
  gateway: {
    id: string;
    department: string;
    agentcore_gateway_id: string;
    gateway_arn: string | null;
    role_arn: string;
    status: string;
    last_synced_at: string | null;
    created_at: string;
    updated_at: string;
  } | null;
}

// Shape from GET /api/v1/dept/resources — the identity service's
// dept_resource_selections table, which is what the "Resources" tab
// writes to. Treat this as the source of truth for "what the dept has
// enabled", filter by resource_type for the MCP and skill sections.
interface DeptResource {
  id: string;
  catalog_id: string;
  resource_type: string;
  resource_id: string;
  resource_name: string;
  description: string | null;
  created_at: string | null;
}

interface DeptTool {
  id: string;
  tool_name: string;
  display_name: string;
  description: string | null;
  implementation_type: string;
  status: string;
  deprecate_until: string | null;
  created_at: string | null;
}

interface DeptToolsResponse {
  items: DeptTool[];
  total: number;
}

function statusColor(status: string): string {
  switch (status) {
    case 'active':
    case 'live':
    case 'approved':
      return 'green';
    case 'pending_approval':
    case 'draft':
      return 'gold';
    case 'rejected':
    case 'removed':
      return 'red';
    case 'deprecating':
      return 'orange';
    default:
      return 'default';
  }
}

function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

export default function DeptGatewayPage() {
  const gatewayQ = useQuery({
    queryKey: ['dept', 'gateway'],
    queryFn: () =>
      apiClient.get<GatewayResponse>('/api/v1/dept/gateway').then((r) => r.data),
  });

  // Single fetch for all dept-enabled resources; split client-side by type.
  const resourcesQ = useQuery({
    queryKey: ['dept', 'resources'],
    queryFn: () =>
      apiClient.get<DeptResource[]>('/api/v1/dept/resources').then((r) => r.data),
  });

  const toolsQ = useQuery({
    queryKey: ['dept', 'tools'],
    queryFn: () =>
      apiClient.get<DeptToolsResponse>('/api/v1/dept/tools').then((r) => r.data),
  });

  const refetchAll = () => {
    gatewayQ.refetch();
    resourcesQ.refetch();
    toolsQ.refetch();
  };

  if (gatewayQ.isLoading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', padding: 64 }}>
        <Spin size="large" />
      </div>
    );
  }

  const gw = gatewayQ.data?.gateway ?? null;
  const dept = gatewayQ.data?.department ?? '—';
  const resources = resourcesQ.data ?? [];
  const mcps = resources.filter((r) => r.resource_type === 'mcp_server');
  const skills = resources.filter((r) => r.resource_type === 'skill');
  const tools = toolsQ.data?.items ?? [];
  const toolsTotal = toolsQ.data?.total ?? 0;
  const livedeprTools = tools.filter((t) => t.status === 'live' || t.status === 'deprecating').length;

  return (
    <>
      <PageHeader
        title="Gateway Status"
        subtitle={`Shared AgentCore gateway for ${dept}`}
        extra={
          <Button
            icon={<ReloadOutlined />}
            onClick={refetchAll}
            loading={
              gatewayQ.isFetching || resourcesQ.isFetching || toolsQ.isFetching
            }
          >
            Refresh
          </Button>
        }
      />

      {gatewayQ.error && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message="Failed to load gateway"
          description={(gatewayQ.error as Error).message}
        />
      )}

      <Card title="Gateway" size="small" style={{ marginBottom: 16 }}>
        {gw ? (
          <Descriptions column={2} size="small">
            <Descriptions.Item label="Department">{gw.department}</Descriptions.Item>
            <Descriptions.Item label="Status">
              <Tag color={statusColor(gw.status)}>{gw.status}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label="AgentCore Gateway ID" span={2}>
              <Text code copyable>
                {gw.agentcore_gateway_id}
              </Text>
            </Descriptions.Item>
            {gw.gateway_arn && (
              <Descriptions.Item label="Gateway ARN" span={2}>
                <Text code style={{ fontSize: 12 }}>
                  {gw.gateway_arn}
                </Text>
              </Descriptions.Item>
            )}
            <Descriptions.Item label="Role ARN" span={2}>
              <Text code style={{ fontSize: 12 }}>
                {gw.role_arn}
              </Text>
            </Descriptions.Item>
            <Descriptions.Item label="Last synced">{fmtDate(gw.last_synced_at)}</Descriptions.Item>
            <Descriptions.Item label="Created">{fmtDate(gw.created_at)}</Descriptions.Item>
          </Descriptions>
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={
              <Space direction="vertical" size={4}>
                <Text type="secondary">
                  No gateway provisioned for <Text strong>{dept}</Text> yet.
                </Text>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  A gateway is created automatically when the first MCP, skill, or department
                  tool becomes active in this department.
                </Text>
              </Space>
            }
          />
        )}
      </Card>

      {/* Summary bar */}
      {gw && (
        <Card size="small" style={{ marginBottom: 16 }}>
          <Space size="large">
            <Space size={6}>
              <ApiOutlined />
              <Text strong>{mcps.length}</Text>
              <Text type="secondary">MCP server{mcps.length === 1 ? '' : 's'}</Text>
            </Space>
            <Space size={6}>
              <SafetyCertificateOutlined />
              <Text strong>{skills.length}</Text>
              <Text type="secondary">skill{skills.length === 1 ? '' : 's'}</Text>
            </Space>
            <Space size={6}>
              <ToolOutlined />
              <Text strong>
                {livedeprTools}/{toolsTotal}
              </Text>
              <Text type="secondary">
                tool{toolsTotal === 1 ? '' : 's'} live
              </Text>
            </Space>
          </Space>
        </Card>
      )}

      <Card
        title={
          <Space>
            <ApiOutlined />
            <span>MCP Servers</span>
            <Tag>{mcps.length}</Tag>
          </Space>
        }
        size="small"
        style={{ marginBottom: 16 }}
      >
        {resourcesQ.isLoading ? (
          <Spin />
        ) : mcps.length === 0 ? (
          <Text type="secondary">No MCP servers enabled.</Text>
        ) : (
          <List
            dataSource={mcps}
            renderItem={(m) => (
              <List.Item>
                <List.Item.Meta
                  title={
                    <Space wrap>
                      <Text strong>{m.resource_name}</Text>
                      <Text type="secondary" style={{ fontSize: 11 }}>
                        <Text code style={{ fontSize: 11 }}>{m.resource_id}</Text>
                      </Text>
                    </Space>
                  }
                  description={
                    <>
                      {m.description && (
                        <div style={{ color: 'var(--ant-color-text-secondary)' }}>
                          {m.description}
                        </div>
                      )}
                      <Text type="secondary" style={{ fontSize: 11 }}>
                        Enabled {fmtDate(m.created_at)}
                      </Text>
                    </>
                  }
                />
              </List.Item>
            )}
          />
        )}
      </Card>

      <Card
        title={
          <Space>
            <SafetyCertificateOutlined />
            <span>Skills</span>
            <Tag>{skills.length}</Tag>
          </Space>
        }
        size="small"
        style={{ marginBottom: 16 }}
      >
        {resourcesQ.isLoading ? (
          <Spin />
        ) : skills.length === 0 ? (
          <Text type="secondary">No skills enabled.</Text>
        ) : (
          <List
            dataSource={skills}
            renderItem={(s) => (
              <List.Item>
                <List.Item.Meta
                  title={
                    <Space wrap>
                      <Text strong>{s.resource_name}</Text>
                      <Text type="secondary" style={{ fontSize: 11 }}>
                        <Text code style={{ fontSize: 11 }}>{s.resource_id}</Text>
                      </Text>
                    </Space>
                  }
                  description={
                    <>
                      {s.description && (
                        <div style={{ color: 'var(--ant-color-text-secondary)' }}>
                          {s.description}
                        </div>
                      )}
                      <Text type="secondary" style={{ fontSize: 11 }}>
                        Enabled {fmtDate(s.created_at)}
                      </Text>
                    </>
                  }
                />
              </List.Item>
            )}
          />
        )}
      </Card>

      <Card
        title={
          <Space>
            <ToolOutlined />
            <span>Department Tools</span>
            <Tag>{toolsTotal}</Tag>
          </Space>
        }
        size="small"
      >
        {toolsQ.isLoading ? (
          <Spin />
        ) : tools.length === 0 ? (
          <Text type="secondary">No department tools defined.</Text>
        ) : (
          <List
            dataSource={tools}
            renderItem={(t) => (
              <List.Item>
                <List.Item.Meta
                  title={
                    <Space wrap>
                      <Text strong>{t.display_name || t.tool_name}</Text>
                      <Tag color={statusColor(t.status)}>{t.status}</Tag>
                      <Tag>{t.implementation_type}</Tag>
                      {t.deprecate_until && (
                        <Tag color="orange">
                          Deprecates {fmtDate(t.deprecate_until)}
                        </Tag>
                      )}
                    </Space>
                  }
                  description={
                    <>
                      {t.description && <div>{t.description}</div>}
                      <Text type="secondary" style={{ fontSize: 11 }}>
                        <Text code style={{ fontSize: 11 }}>{t.tool_name}</Text>
                        {' · '}
                        Created {fmtDate(t.created_at)}
                      </Text>
                    </>
                  }
                />
              </List.Item>
            )}
          />
        )}
      </Card>
    </>
  );
}
