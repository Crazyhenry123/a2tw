import React, { useEffect, useMemo, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  Alert,
  Card,
  Col,
  Empty,
  Input,
  Progress,
  Row,
  Segmented,
  Select,
  Space,
  Spin,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
} from 'antd';
import {
  ReloadOutlined,
  ThunderboltOutlined,
  WarningOutlined,
  FieldTimeOutlined,
  UserOutlined,
} from '@ant-design/icons';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { PageHeader } from '@a2tw/design-system';
import {
  useMonitoringDeployments,
  useRuntimeMetrics,
  useRuntimeLogs,
  useRuntimeStatus,
  type MetricSeries,
} from '@a2tw/api-client';

const { Text, Title } = Typography;

const PERIOD_OPTIONS = [
  { label: '15m', value: 15 },
  { label: '1h', value: 60 },
  { label: '6h', value: 360 },
  { label: '24h', value: 1440 },
];

function statusColor(status: string): string {
  const up = status?.toUpperCase() || '';
  if (up === 'READY' || up === 'ACTIVE') return 'green';
  if (up === 'CREATING' || up === 'UPDATING') return 'blue';
  if (up === 'NOT_DEPLOYED' || up === 'NOT_FOUND') return 'default';
  if (up === 'DELETING' || up === 'DELETED') return 'orange';
  if (up === 'FAILED' || up === 'UNKNOWN') return 'red';
  return 'default';
}

function healthColor(status?: string): string {
  if (status === 'healthy') return '#52c41a';
  if (status === 'degraded') return '#faad14';
  if (status === 'critical') return '#f5222d';
  return '#bfbfbf';
}

function seriesChartData(s?: MetricSeries) {
  if (!s || !s.timestamps?.length) return [];
  return s.timestamps.map((t, i) => ({
    t,
    label: new Date(t).toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
    }),
    value: s.values[i] ?? 0,
  }));
}

function MetricsTab({
  deploymentId,
  periodMinutes,
}: {
  deploymentId: string;
  periodMinutes: number;
}) {
  const { data, isLoading, error } = useRuntimeMetrics(deploymentId, periodMinutes);

  if (isLoading) return <Spin />;
  if (error) {
    return <Alert type="error" message="Failed to load metrics" description={String(error)} />;
  }
  if (!data?.available) {
    return (
      <Alert
        type="info"
        message="No runtime metrics yet"
        description={data?.reason || 'The runtime has not been provisioned.'}
      />
    );
  }

  if (!data.ever_invoked) {
    return (
      <Alert
        type="info"
        showIcon
        message="Runtime has never been invoked"
        description="Bedrock AgentCore only publishes CloudWatch metrics after the first invocation. Send a test request to your agent and metrics will appear here within ~1 minute."
      />
    );
  }

  const invocations = data.runtime.invocations;
  const latency = data.runtime.latency;
  const systemErrors = data.runtime.systemerrors?.total ?? 0;
  const userErrors = data.runtime.usererrors?.total ?? 0;
  const throttles = data.runtime.throttles?.total ?? 0;
  const sessions = data.runtime.sessions?.latest ?? 0;
  const invTotal = invocations?.total ?? 0;
  const errTotal = systemErrors + userErrors;
  const errRate = invTotal > 0 ? (errTotal / invTotal) * 100 : 0;

  return (
    <>
      <Row gutter={[16, 16]}>
        <Col xs={12} md={6}>
          <Card>
            <Statistic
              title="Invocations"
              value={invTotal}
              prefix={<ThunderboltOutlined />}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card>
            <Statistic
              title="Error rate"
              value={errRate}
              precision={2}
              suffix="%"
              valueStyle={{ color: errRate > 1 ? '#f5222d' : undefined }}
              prefix={<WarningOutlined />}
            />
            <Text type="secondary" style={{ fontSize: 12 }}>
              {systemErrors} system · {userErrors} user
            </Text>
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card>
            <Statistic
              title="Avg latency"
              value={latency?.latest ?? 0}
              precision={0}
              suffix=" ms"
              prefix={<FieldTimeOutlined />}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card>
            <Statistic
              title="Active sessions"
              value={sessions}
              prefix={<UserOutlined />}
            />
            <Text type="secondary" style={{ fontSize: 12 }}>
              {throttles} throttles
            </Text>
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} md={12}>
          <Card title="Invocations over time" size="small">
            <ResponsiveContainer width="100%" height={220}>
              <AreaChart data={seriesChartData(invocations)}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
                <XAxis dataKey="label" fontSize={11} />
                <YAxis allowDecimals={false} fontSize={11} />
                <Tooltip />
                <Area
                  dataKey="value"
                  stroke="#1B65F1"
                  fill="#1B65F1"
                  fillOpacity={0.2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </Card>
        </Col>
        <Col xs={24} md={12}>
          <Card title="Latency (ms)" size="small">
            <ResponsiveContainer width="100%" height={220}>
              <AreaChart data={seriesChartData(latency)}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
                <XAxis dataKey="label" fontSize={11} />
                <YAxis fontSize={11} />
                <Tooltip />
                <Area
                  dataKey="value"
                  stroke="#6366F1"
                  fill="#6366F1"
                  fillOpacity={0.2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </Card>
        </Col>
      </Row>

      {(data.gateway.latency || data.gateway.duration) && (
        <Card title="Gateway latency (recent)" size="small" style={{ marginTop: 16 }}>
          <Row gutter={16}>
            {(['latency', 'duration'] as const).map((k) => {
              const g = data.gateway[k];
              if (!g) return null;
              return (
                <Col xs={24} md={12} key={k}>
                  <Card size="small" style={{ background: 'transparent' }}>
                    <Text strong style={{ textTransform: 'capitalize' }}>
                      {k}
                    </Text>
                    <Row gutter={8} style={{ marginTop: 8 }}>
                      <Col span={8}>
                        <Statistic title="p50" value={g.p50} precision={0} suffix=" ms" />
                      </Col>
                      <Col span={8}>
                        <Statistic title="p90" value={g.p90} precision={0} suffix=" ms" />
                      </Col>
                      <Col span={8}>
                        <Statistic title="p99" value={g.p99} precision={0} suffix=" ms" />
                      </Col>
                    </Row>
                  </Card>
                </Col>
              );
            })}
          </Row>
        </Card>
      )}
    </>
  );
}

function LogsTab({ deploymentId }: { deploymentId: string }) {
  const [filterPattern, setFilterPattern] = useState<string>('');
  const [sinceMinutes, setSinceMinutes] = useState(60);
  const { data, isLoading, error, refetch, isFetching } = useRuntimeLogs(
    deploymentId,
    sinceMinutes,
    200,
    filterPattern || undefined,
  );

  if (isLoading) return <Spin />;
  if (error) {
    return <Alert type="error" message="Failed to load logs" description={String(error)} />;
  }
  if (!data?.available) {
    return (
      <Alert
        type="info"
        message="No logs available"
        description={data?.reason || 'The runtime has not been provisioned.'}
      />
    );
  }

  const columns = [
    {
      title: 'Time',
      dataIndex: 'timestamp',
      key: 'timestamp',
      width: 180,
      render: (v: string) => new Date(v).toLocaleString(),
    },
    {
      title: 'Session',
      dataIndex: 'stream',
      key: 'stream',
      width: 220,
      render: (v: string) => (
        <code style={{ fontSize: 11 }}>{v?.slice(0, 24)}{v?.length > 24 ? '…' : ''}</code>
      ),
    },
    {
      title: 'Message',
      dataIndex: 'message',
      key: 'message',
      render: (v: string) => (
        <code style={{ fontSize: 12, whiteSpace: 'pre-wrap' }}>{v}</code>
      ),
    },
  ];

  return (
    <Card size="small">
      <Space style={{ marginBottom: 12 }} wrap>
        <Input.Search
          placeholder="CloudWatch filter pattern (e.g. ERROR)"
          style={{ width: 320 }}
          allowClear
          enterButton="Filter"
          loading={isFetching}
          onSearch={setFilterPattern}
        />
        <Segmented
          options={PERIOD_OPTIONS}
          value={sinceMinutes}
          onChange={(v) => setSinceMinutes(Number(v))}
        />
        <ReloadOutlined onClick={() => refetch()} style={{ cursor: 'pointer' }} />
        <Text type="secondary">{data.events.length} events</Text>
      </Space>
      <Table
        dataSource={data.events}
        columns={columns}
        rowKey={(r) => r.event_id || `${r.timestamp}-${r.stream}-${r.message.slice(0, 20)}`}
        size="small"
        pagination={{ pageSize: 50 }}
        locale={{ emptyText: <Empty description="No log events in this window" /> }}
      />
    </Card>
  );
}

function StatusTab({ deploymentId }: { deploymentId: string }) {
  const { data, isLoading, error } = useRuntimeStatus(deploymentId);

  if (isLoading) return <Spin />;
  if (error) {
    return <Alert type="error" message="Failed to load runtime status" description={String(error)} />;
  }
  if (!data) return null;

  return (
    <Card>
      <Row gutter={[16, 16]}>
        <Col xs={24} md={8}>
          <Statistic
            title="Runtime status"
            formatter={() => <Tag color={statusColor(data.status)}>{data.status}</Tag>}
          />
          {data.failure_reason && (
            <Alert
              type="error"
              style={{ marginTop: 8 }}
              message={data.failure_reason}
              showIcon
            />
          )}
        </Col>
        <Col xs={24} md={8}>
          <Statistic
            title="Endpoint status"
            formatter={() =>
              data.endpoint_status ? (
                <Tag color={statusColor(data.endpoint_status)}>{data.endpoint_status}</Tag>
              ) : (
                <Text type="secondary">—</Text>
              )
            }
          />
        </Col>
        <Col xs={24} md={8}>
          <Statistic
            title="Last updated"
            formatter={() => (
              <Text>
                {data.last_updated_at
                  ? new Date(data.last_updated_at).toLocaleString()
                  : '—'}
              </Text>
            )}
          />
        </Col>
      </Row>

      <div style={{ marginTop: 24 }}>
        <Title level={5} style={{ marginBottom: 8 }}>
          Identifiers
        </Title>
        <Row gutter={[16, 8]}>
          <Col span={24}>
            <Text type="secondary">Runtime ID: </Text>
            <code>{data.runtime_id || '—'}</code>
          </Col>
          {data.runtime_version && (
            <Col span={24}>
              <Text type="secondary">Runtime version: </Text>
              <code>{data.runtime_version}</code>
            </Col>
          )}
          {data.runtime_arn && (
            <Col span={24}>
              <Text type="secondary">Runtime ARN: </Text>
              <code style={{ fontSize: 11 }}>{data.runtime_arn}</code>
            </Col>
          )}
          {data.endpoint_arn && (
            <Col span={24}>
              <Text type="secondary">Endpoint ARN: </Text>
              <code style={{ fontSize: 11 }}>{data.endpoint_arn}</code>
            </Col>
          )}
        </Row>
      </div>
    </Card>
  );
}

function HealthGauge({
  deploymentId,
  periodMinutes,
}: {
  deploymentId: string;
  periodMinutes: number;
}) {
  const { data } = useRuntimeMetrics(deploymentId, periodMinutes);
  const hs = data?.health_score;
  const score = typeof hs?.score === 'number' ? hs.score : 0;
  const status = hs?.status || 'unknown';

  return (
    <Card size="small" style={{ minWidth: 260 }}>
      <Space align="center">
        <Progress
          type="circle"
          percent={score}
          size={72}
          strokeColor={healthColor(status)}
          format={(p) => `${p}`}
        />
        <div>
          <Text type="secondary">Health</Text>
          <br />
          <Tag color={healthColor(status)} style={{ textTransform: 'capitalize', marginTop: 4 }}>
            {status}
          </Tag>
        </div>
      </Space>
    </Card>
  );
}

function MonitoringPage() {
  const { deploymentId: urlId } = useParams<{ deploymentId?: string }>();
  const navigate = useNavigate();
  const [periodMinutes, setPeriodMinutes] = useState(60);
  const { data: deployments, isLoading: loadingDeps } = useMonitoringDeployments();

  const [selectedId, setSelectedId] = useState<string | undefined>(urlId);

  // Keep state in sync when the user navigates (back/forward, deep link)
  // without racing against our own navigate() call in handleSelect.
  useEffect(() => {
    if (urlId && urlId !== selectedId) setSelectedId(urlId);
  }, [urlId, selectedId]);

  const resolvedId = useMemo(() => {
    if (selectedId) return selectedId;
    const first = deployments?.find((d) => d.has_runtime) || deployments?.[0];
    return first?.id;
  }, [selectedId, deployments]);

  const handleSelect = (id: string) => {
    setSelectedId(id);
    navigate(`/monitoring/${id}`, { replace: true });
  };

  if (loadingDeps) return <Spin />;

  if (!deployments?.length) {
    return (
      <div>
        <PageHeader title="Monitoring" subtitle="Metrics, logs, and runtime status for deployed agents" />
        <Card>
          <Empty description="No deployments yet — deploy an agent first." />
        </Card>
      </div>
    );
  }

  return (
    <div>
      <PageHeader title="Monitoring" subtitle="Metrics, logs, and runtime status for deployed agents" />
      <Card size="small" style={{ marginBottom: 16 }}>
        <Row gutter={[16, 12]} align="middle">
          <Col flex="auto">
            <Space size={12} wrap>
              <Text strong>Deployment</Text>
              <Select
                style={{ minWidth: 420 }}
                value={resolvedId}
                onChange={handleSelect}
                // Searchable by workspace / system_type / id suffix.
                // showSearch with a text-based filterOption keeps the
                // dropdown usable even when there are many deployments.
                showSearch
                optionFilterProp="searchText"
                options={deployments.map((d) => {
                  const workspace = d.workspace_name || d.workspace_id.slice(0, 8);
                  const systemLabel =
                    d.system_type && d.system_type.trim()
                      ? d.system_type
                      : 'multi-agent system';
                  const startedAt = d.started_at
                    ? new Date(d.started_at).toLocaleString(undefined, {
                        month: 'short',
                        day: 'numeric',
                        hour: '2-digit',
                        minute: '2-digit',
                      })
                    : null;
                  return {
                    value: d.id,
                    searchText: [
                      workspace,
                      systemLabel,
                      d.id.slice(0, 8),
                      d.runtime_id ?? '',
                      d.status,
                    ].join(' '),
                    label: (
                      <Space size={6} wrap={false}>
                        <Tag color={d.has_runtime ? 'green' : 'default'}>
                          {d.status}
                        </Tag>
                        <Text strong style={{ fontSize: 13 }}>
                          {workspace}
                        </Text>
                        <Text type="secondary" style={{ fontSize: 12 }}>
                          · {systemLabel}
                        </Text>
                        {startedAt && (
                          <Text type="secondary" style={{ fontSize: 11 }}>
                            · {startedAt}
                          </Text>
                        )}
                      </Space>
                    ),
                  };
                })}
              />
              <Segmented
                options={PERIOD_OPTIONS}
                value={periodMinutes}
                onChange={(v) => setPeriodMinutes(Number(v))}
              />
            </Space>
          </Col>
          <Col>
            {resolvedId && (
              <HealthGauge deploymentId={resolvedId} periodMinutes={periodMinutes} />
            )}
          </Col>
        </Row>
      </Card>

      {resolvedId ? (
        <Tabs
          defaultActiveKey="metrics"
          items={[
            {
              key: 'metrics',
              label: 'Metrics',
              children: <MetricsTab deploymentId={resolvedId} periodMinutes={periodMinutes} />,
            },
            {
              key: 'logs',
              label: 'Logs',
              children: <LogsTab deploymentId={resolvedId} />,
            },
            {
              key: 'status',
              label: 'Runtime status',
              children: <StatusTab deploymentId={resolvedId} />,
            },
          ]}
        />
      ) : null}
    </div>
  );
}

export default MonitoringPage;
