import React, { useState } from 'react';
import { Alert, Button, Card, Col, Drawer, Row, Select, Space, Statistic, Table, Tag, Typography, DatePicker } from 'antd';
import {
  CheckCircleOutlined, CloseCircleOutlined, ExclamationCircleOutlined,
  SafetyCertificateOutlined, SyncOutlined,
} from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { usePolicyDecisions, useSyncPolicyDecisions } from '@a2tw/api-client';
import { useAppStore } from '../../app/store';

const { Text, Title, Paragraph } = Typography;
const { RangePicker } = DatePicker;

const DECISION_COLORS: Record<string, string> = {
  ALLOW: 'success',
  DENY: 'error',
  DEFER: 'warning',
  STEP_UP: 'processing',
  MODIFY: 'purple',
};

const DECISION_ICONS: Record<string, React.ReactNode> = {
  ALLOW: <CheckCircleOutlined />,
  DENY: <CloseCircleOutlined />,
  DEFER: <ExclamationCircleOutlined />,
};

export default function PolicyDashboardPage() {
  const user = useAppStore((s) => s.user);
  const subtitle = user?.role_level === 0
    ? 'Platform-wide tool-call decision audit log'
    : user?.role_level === 1
    ? `Tool-call decisions for ${user.department || 'your'} department`
    : 'Tool-call decisions for your agents';

  const [filterDecision, setFilterDecision] = useState<string | undefined>();
  const [filterAgent, setFilterAgent] = useState<string | undefined>();
  const [selectedRecord, setSelectedRecord] = useState<any>(null);
  const [lastSyncTime, setLastSyncTime] = useState<string | null>(null);

  const syncMutation = useSyncPolicyDecisions();

  const handleSync = () => {
    syncMutation.mutate(undefined, {
      onSuccess: (data: any) => {
        setLastSyncTime(new Date().toLocaleString());
      },
    });
  };

  const { data: decisions, isLoading } = usePolicyDecisions({
    decision: filterDecision,
    agent_id: filterAgent,
    limit: 100,
  });

  const decisionList = Array.isArray(decisions) ? decisions : [];

  // Summary stats
  const totalCount = decisionList.length;
  const allowCount = decisionList.filter((d: any) => d.decision === 'ALLOW').length;
  const denyCount = decisionList.filter((d: any) => d.decision === 'DENY').length;
  const deferCount = decisionList.filter((d: any) => d.decision === 'DEFER').length;

  const columns = [
    {
      title: 'Time',
      dataIndex: 'decided_at',
      key: 'decided_at',
      width: 170,
      render: (v: string) => v ? new Date(v).toLocaleString() : '-',
      sorter: (a: any, b: any) => new Date(a.decided_at).getTime() - new Date(b.decided_at).getTime(),
      defaultSortOrder: 'descend' as const,
    },
    {
      title: 'Tool',
      dataIndex: 'tool_name',
      key: 'tool_name',
      width: 180,
      render: (v: string) => <Text code>{v}</Text>,
    },
    {
      title: 'Decision',
      dataIndex: 'decision',
      key: 'decision',
      width: 110,
      render: (v: string) => (
        <Tag color={DECISION_COLORS[v] || 'default'} icon={DECISION_ICONS[v]}>
          {v}
        </Tag>
      ),
      filters: [
        { text: 'ALLOW', value: 'ALLOW' },
        { text: 'DENY', value: 'DENY' },
        { text: 'DEFER', value: 'DEFER' },
        { text: 'STEP_UP', value: 'STEP_UP' },
        { text: 'MODIFY', value: 'MODIFY' },
      ],
      onFilter: (value: any, record: any) => record.decision === value,
    },
    {
      title: 'Reason',
      dataIndex: 'reason',
      key: 'reason',
      ellipsis: true,
      render: (v: string) => v || <Text type="secondary">-</Text>,
    },
    {
      title: 'Agent',
      dataIndex: 'agent_id',
      key: 'agent_id',
      width: 120,
      ellipsis: true,
      render: (v: string) => <Text type="secondary">{v?.substring(0, 8)}...</Text>,
    },
    {
      title: 'Latency',
      dataIndex: 'latency_ms',
      key: 'latency_ms',
      width: 90,
      align: 'right' as const,
      render: (v: number) => v != null ? `${v}ms` : '-',
      sorter: (a: any, b: any) => (a.latency_ms || 0) - (b.latency_ms || 0),
    },
  ];

  return (
    <>
      <PageHeader
        title={user?.role_level === 0 ? 'Policy Gate Dashboard — All Decisions' : user?.role_level === 1 ? `Policy Gate Dashboard — ${user.department || 'Department'}` : 'Policy Gate — My Agents'}
        subtitle={subtitle}
        breadcrumbs={[{ title: 'Governance' }, { title: 'Policy Gate' }]}
      />

      <Alert
        type="info"
        showIcon
        message="Live Agent Decision Monitor"
        description="Decisions shown here are synced from AgentCore Policy Engine on deployed agent runtimes. Tool calls are evaluated against your Cedar policies in real-time during agent execution."
        style={{ marginBottom: 16 }}
      />

      {/* Summary Cards */}
      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic title="Total Decisions" value={totalCount} prefix={<SafetyCertificateOutlined />} />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic title="Allowed" value={allowCount} valueStyle={{ color: '#52c41a' }} prefix={<CheckCircleOutlined />} />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic title="Denied" value={denyCount} valueStyle={{ color: '#ff4d4f' }} prefix={<CloseCircleOutlined />} />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic title="Deferred" value={deferCount} valueStyle={{ color: '#faad14' }} prefix={<ExclamationCircleOutlined />} />
          </Card>
        </Col>
      </Row>

      {/* Filters */}
      <Card size="small" style={{ marginBottom: 16 }}>
        <Space>
          <Select
            placeholder="Decision"
            allowClear
            value={filterDecision}
            onChange={setFilterDecision}
            options={[
              { value: 'ALLOW', label: 'ALLOW' },
              { value: 'DENY', label: 'DENY' },
              { value: 'DEFER', label: 'DEFER' },
              { value: 'STEP_UP', label: 'STEP_UP' },
              { value: 'MODIFY', label: 'MODIFY' },
            ]}
            style={{ width: 120 }}
          />
          <Select
            placeholder="Agent ID"
            allowClear
            value={filterAgent}
            onChange={setFilterAgent}
            style={{ width: 200 }}
            showSearch
            options={[...new Set(decisionList.map((d: any) => d.agent_id))].map((id: any) => ({ value: id, label: id?.substring(0, 12) + '...' }))}
          />
        </Space>
      </Card>

      {/* Sync Status */}
      <Space style={{ marginBottom: 8 }}>
        <Text type="secondary">
          Last synced: {lastSyncTime || 'Never'}
        </Text>
        <Button
          size="small"
          icon={<SyncOutlined spin={syncMutation.isPending} />}
          onClick={handleSync}
          loading={syncMutation.isPending}
        >
          Sync Now
        </Button>
      </Space>

      {/* Decisions Table or Empty State */}
      {decisionList.length === 0 && !isLoading ? (
        <Card style={{ textAlign: 'center', padding: 40 }}>
          <SafetyCertificateOutlined style={{ fontSize: 48, color: '#d9d9d9', marginBottom: 16 }} />
          <Title level={4} type="secondary">No decisions yet</Title>
          <Paragraph type="secondary">
            Tool-call decisions will appear here once your AI systems are deployed
            and agents start making tool calls through the AgentCore Gateway.
          </Paragraph>
          <Space direction="vertical" size="small">
            <Text type="secondary">To see decisions:</Text>
            <Text>1. Create and activate Cedar policies</Text>
            <Text>2. Deploy your workspace</Text>
            <Text>3. Decisions sync automatically from AgentCore</Text>
          </Space>
        </Card>
      ) : (
        <Table
          columns={columns}
          dataSource={decisionList}
          rowKey="id"
          loading={isLoading}
          size="small"
          pagination={{ pageSize: 25, showSizeChanger: true, showTotal: (t) => `${t} decisions` }}
          onRow={(record) => ({
            onClick: () => setSelectedRecord(record),
            style: { cursor: 'pointer' },
          })}
        />
      )}

      {/* Detail Drawer */}
      <Drawer
        title="Decision Detail"
        open={!!selectedRecord}
        onClose={() => setSelectedRecord(null)}
        width={480}
      >
        {selectedRecord && (
          <Space direction="vertical" size="middle" style={{ width: '100%' }}>
            <div>
              <Text type="secondary">Decision ID</Text>
              <div><Text copyable>{selectedRecord.id}</Text></div>
            </div>
            <div>
              <Text type="secondary">Decision</Text>
              <div><Tag color={DECISION_COLORS[selectedRecord.decision]}>{selectedRecord.decision}</Tag></div>
            </div>
            <div>
              <Text type="secondary">Tool</Text>
              <div><Text code>{selectedRecord.tool_name}</Text></div>
            </div>
            <div>
              <Text type="secondary">Agent ID</Text>
              <div><Text copyable>{selectedRecord.agent_id}</Text></div>
            </div>
            {selectedRecord.session_id && (
              <div>
                <Text type="secondary">Session ID</Text>
                <div><Text copyable>{selectedRecord.session_id}</Text></div>
              </div>
            )}
            {selectedRecord.mob_id && (
              <div>
                <Text type="secondary">MOB ID</Text>
                <div><Text copyable>{selectedRecord.mob_id}</Text></div>
              </div>
            )}
            {selectedRecord.reason && (
              <div>
                <Text type="secondary">Reason</Text>
                <div>{selectedRecord.reason}</div>
              </div>
            )}
            {selectedRecord.tool_args && (
              <div>
                <Text type="secondary">Tool Arguments</Text>
                <pre style={{
                  background: '#f5f5f5', padding: 12, borderRadius: 6,
                  fontSize: 12, fontFamily: 'monospace', maxHeight: 300, overflow: 'auto',
                }}>
                  {JSON.stringify(selectedRecord.tool_args, null, 2)}
                </pre>
              </div>
            )}
            {selectedRecord.policy_ids?.length > 0 && (
              <div>
                <Text type="secondary">Policy IDs</Text>
                <div>
                  {selectedRecord.policy_ids.map((pid: string) => (
                    <Tag key={pid}>{pid.substring(0, 8)}...</Tag>
                  ))}
                </div>
              </div>
            )}
            <div>
              <Text type="secondary">Latency</Text>
              <div>{selectedRecord.latency_ms}ms</div>
            </div>
            <div>
              <Text type="secondary">Decided At</Text>
              <div>{new Date(selectedRecord.decided_at).toLocaleString()}</div>
            </div>
          </Space>
        )}
      </Drawer>
    </>
  );
}
