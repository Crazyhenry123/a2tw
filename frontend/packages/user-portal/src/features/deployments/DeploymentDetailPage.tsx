/**
 * DeploymentDetailPage — Phase 5 timeline UI.
 *
 * Renders the 8-step deploy pipeline as a GitHub-Actions-style vertical
 * timeline. Each step card aggregates its events from /events (backlog)
 * + /events/stream (live), shows a status icon + duration, can be
 * expanded to show per-substep events, and has a per-step Retry button
 * when the step has failed.
 */

import React, { useMemo } from 'react';
import { useParams, Link } from 'react-router-dom';
import {
  Card, Typography, Tag, Space, Button, Collapse, Spin, Alert, Badge,
  Popconfirm, Progress, message,
} from 'antd';
import {
  CheckCircleTwoTone, CloseCircleTwoTone, ClockCircleOutlined,
  ThunderboltOutlined, ReloadOutlined, LinkOutlined,
} from '@ant-design/icons';
import {
  useDeployment,
  useDeploymentEvents,
  useDeploymentEventsFetch,
  useRetryFromStep,
  type DeploymentEvent,
} from '@a2tw/api-client';
import { PageHeader, StatusBadge } from '@a2tw/design-system';

const { Text, Title } = Typography;

const STEP_ORDER = [
  'validate_and_scan',
  'configure_identity',
  'configure_gateway',
  'configure_policy',
  'bind_resources',
  'package',
  'deploy',
  'post_deploy',
] as const;

const STEP_LABELS: Record<string, string> = {
  validate_and_scan: 'Validate & Scan',
  configure_identity: 'Configure Identity',
  configure_gateway: 'Configure Gateway',
  configure_policy: 'Configure Policy',
  bind_resources: 'Bind Resources',
  package: 'Package',
  deploy: 'Deploy',
  post_deploy: 'Post-deploy',
};

type StepStatus = 'pending' | 'running' | 'succeeded' | 'failed';

interface StepView {
  name: string;
  label: string;
  status: StepStatus;
  events: DeploymentEvent[];
  durationMs: number | null;
}

const AWS_REGION = 'us-east-1';

function arnDeepLink(kind: string, id: string): string | null {
  // Best-effort mapping of resource kind → AWS console deep-link.
  const base = `https://console.aws.amazon.com/bedrock/home?region=${AWS_REGION}#/agent-core`;
  switch (kind) {
    case 'runtime_id':
    case 'runtime_arn':
      return `${base}/runtime/${id}`;
    case 'gateway_id':
      return `${base}/gateway/${id}`;
    case 'policy_engine_id':
      return `${base}/policy/${id}`;
    case 'memory_id':
      return `${base}/memory/${id}`;
    case 'workload_identity_id':
      return `${base}/identity/${id}`;
    case 'registry_id':
      return `${base}/registry/${id}`;
    default:
      return null;
  }
}

function StatusIcon({ status }: { status: StepStatus }) {
  if (status === 'succeeded') return <CheckCircleTwoTone twoToneColor="#52c41a" style={{ fontSize: 20 }} />;
  if (status === 'failed') return <CloseCircleTwoTone twoToneColor="#ff4d4f" style={{ fontSize: 20 }} />;
  if (status === 'running') return <ThunderboltOutlined style={{ fontSize: 20, color: '#faad14' }} />;
  return <ClockCircleOutlined style={{ fontSize: 20, color: '#bfbfbf' }} />;
}

function LevelBadge({ level }: { level: DeploymentEvent['level'] }) {
  const colors: Record<string, string> = {
    info: 'blue', warn: 'orange', error: 'red', success: 'green',
  };
  return <Tag color={colors[level] || 'default'}>{level}</Tag>;
}

function EventRow({ ev }: { ev: DeploymentEvent }) {
  const detailKeys = ev.detail ? Object.keys(ev.detail) : [];
  return (
    <div style={{ padding: '6px 0', borderBottom: '1px solid var(--ant-color-border-secondary)' }}>
      <Space size="small" wrap>
        <Text type="secondary" style={{ fontSize: 12, fontFamily: 'monospace' }}>
          {ev.created_at ? new Date(ev.created_at).toLocaleTimeString() : ''}
        </Text>
        <LevelBadge level={ev.level} />
        {ev.substep ? <Tag>{ev.substep}</Tag> : null}
        <Text>{ev.message}</Text>
      </Space>
      {detailKeys.length > 0 && (
        <Collapse
          ghost
          size="small"
          items={[{
            key: 'detail',
            label: <Text type="secondary" style={{ fontSize: 12 }}>detail ({detailKeys.length} keys)</Text>,
            children: (
              <pre style={{
                margin: 0, padding: 8, fontSize: 12,
                background: 'var(--ant-color-fill-tertiary)',
                borderRadius: 4, overflow: 'auto',
              }}>
                {JSON.stringify(ev.detail, null, 2)}
              </pre>
            ),
          }]}
        />
      )}
    </div>
  );
}

function groupEventsByStep(events: DeploymentEvent[], currentStep: string | undefined): StepView[] {
  const byStep: Record<string, DeploymentEvent[]> = {};
  for (const ev of events) {
    (byStep[ev.step] ||= []).push(ev);
  }

  const currentIdx = currentStep ? STEP_ORDER.indexOf(currentStep as any) : -1;

  return STEP_ORDER.map((name, idx) => {
    const stepEvents = byStep[name] || [];
    const hasError = stepEvents.some((e) => e.level === 'error');
    const hasEnd = stepEvents.some((e) => e.substep === 'end' && e.level === 'success');
    let status: StepStatus;
    if (hasError) status = 'failed';
    else if (hasEnd) status = 'succeeded';
    else if (currentIdx >= 0 && idx === currentIdx) status = 'running';
    else if (currentIdx >= 0 && idx < currentIdx) status = 'succeeded';
    else status = 'pending';

    const endEv = stepEvents.find((e) => e.substep === 'end');
    const durationMs = endEv?.detail?.duration_ms ?? null;

    return {
      name, label: STEP_LABELS[name] || name,
      status, events: stepEvents,
      durationMs: typeof durationMs === 'number' ? durationMs : null,
    };
  });
}

function ResourceLinks({ resources }: { resources: Record<string, any> | null | undefined }) {
  if (!resources) return null;
  const entries = Object.entries(resources).filter(
    ([, v]) => typeof v === 'string' && v.length > 0,
  );
  if (!entries.length) return null;
  return (
    <Card size="small" title="AgentCore Resources" style={{ marginBottom: 16 }}>
      <Space direction="vertical" size={4} style={{ width: '100%' }}>
        {entries.map(([key, val]) => {
          const deep = arnDeepLink(key, String(val));
          return (
            <div key={key} style={{ display: 'flex', gap: 8, alignItems: 'baseline' }}>
              <Text type="secondary" style={{ fontSize: 12, width: 180, flexShrink: 0 }}>
                {key}
              </Text>
              <Text code style={{ fontSize: 12, wordBreak: 'break-all' }}>{String(val)}</Text>
              {deep ? (
                <a href={deep} target="_blank" rel="noreferrer">
                  <LinkOutlined /> AWS
                </a>
              ) : null}
            </div>
          );
        })}
      </Space>
    </Card>
  );
}

function DeploymentDetailPage() {
  const { deploymentId = '' } = useParams<{ deploymentId: string }>();
  const { data: deployment, isLoading } = useDeployment(deploymentId);
  const { data: backlog } = useDeploymentEventsFetch(deploymentId, 0);
  const { events: liveEvents, connected, terminalStatus } = useDeploymentEvents(deploymentId);
  const retry = useRetryFromStep();

  // Merge backlog + live, dedupe by sequence_num.
  const allEvents = useMemo(() => {
    const map = new Map<number, DeploymentEvent>();
    for (const e of backlog || []) map.set(e.sequence_num, e);
    for (const e of liveEvents) map.set(e.sequence_num, e);
    return Array.from(map.values()).sort((a, b) => a.sequence_num - b.sequence_num);
  }, [backlog, liveEvents]);

  const steps = useMemo(
    () => groupEventsByStep(allEvents, deployment?.current_step),
    [allEvents, deployment?.current_step],
  );

  if (isLoading) return <Spin />;
  if (!deployment) {
    return (
      <div style={{ padding: 24, maxWidth: 560 }}>
        <Alert
          type="error"
          showIcon
          message="Deployment not found"
          description={
            <>
              <div>
                The deployment ID in the URL doesn't exist or isn't
                visible to your account.
              </div>
              <div style={{ marginTop: 8, fontSize: 12, color: '#666' }}>
                This can happen if the deployment was triggered by a
                different user or the package has been rebuilt since.
                Open the package to see the latest deployment link.
              </div>
              <div style={{ marginTop: 12 }}>
                <Link to="/workspaces">← Back to workspaces</Link>
              </div>
            </>
          }
        />
      </div>
    );
  }

  const status = terminalStatus || deployment.status;

  const handleRetry = async (step: string) => {
    try {
      await retry.mutateAsync({ deploymentId, step });
      message.success(`Retrying from step '${step}'`);
    } catch (e: any) {
      message.error(e?.response?.data?.detail || 'Retry failed');
    }
  };

  // Overall progress — derive from step statuses so the bar reflects
  // real pipeline state, not just an elapsed-time animation. Running
  // step counts as half-done so the bar moves while the deploy is
  // mid-step (otherwise it stays flat between two step transitions).
  const completedSteps = steps.filter((s) => s.status === 'succeeded').length;
  const runningSteps = steps.filter((s) => s.status === 'running').length;
  const totalSteps = steps.length || deployment.total_steps || 8;
  const progressPct = Math.round(
    ((completedSteps + 0.5 * runningSteps) / totalSteps) * 100,
  );
  const isTerminal = status === 'deployed' || status === 'failed'
    || status === 'stopped';
  const progressStatus = status === 'failed' ? 'exception'
    : status === 'deployed' ? 'success'
    : 'active';

  return (
    <div>
      <PageHeader
        title={`Deployment ${deploymentId.slice(0, 8)}`}
        subtitle={
          <Space>
            <StatusBadge status={status} />
            <Text type="secondary">
              Proposal: <Link to={`/workspaces/${deployment.workspace_id}`}>
                {deployment.proposal_id.slice(0, 8)}…
              </Link>
            </Text>
            {deployment.retry_count ? (
              <Tag color="purple">Retries: {deployment.retry_count}</Tag>
            ) : null}
            <Badge
              status={connected ? 'processing' : 'default'}
              text={connected ? 'Live' : 'Disconnected'}
            />
          </Space>
        }
        breadcrumbs={[
          { title: 'Workspaces', href: '/workspaces' },
          {
            title: 'Workspace',
            href: `/workspaces/${deployment.workspace_id}`,
          },
          {
            title: 'Package',
            href: `/workspaces/${deployment.workspace_id}/proposals/${deployment.proposal_id}/package`,
          },
          { title: 'Deployment' },
        ]}
      />

      {/* Overall progress bar — visible headline progress for the
          8-step pipeline. Percent updates live as SSE events arrive. */}
      <Card style={{ marginBottom: 16 }}>
        <Space direction="vertical" style={{ width: '100%' }} size={8}>
          <Space style={{ width: '100%', justifyContent: 'space-between' }}>
            <Text strong>
              {isTerminal
                ? (status === 'deployed'
                    ? '🚀 Deployed'
                    : status === 'failed'
                      ? '❌ Deployment failed'
                      : '⏸ Stopped')
                : `Running — step ${completedSteps + runningSteps}/${totalSteps}`}
            </Text>
            <Text type="secondary" style={{ fontSize: 12 }}>
              {deployment.current_step && !isTerminal
                ? `current: ${deployment.current_step.replace(/_/g, ' ')}`
                : deployment.completed_at
                  ? `finished ${new Date(deployment.completed_at).toLocaleTimeString()}`
                  : `started ${new Date(deployment.started_at).toLocaleTimeString()}`}
            </Text>
          </Space>
          <Progress
            percent={progressPct}
            status={progressStatus}
            strokeColor={
              status === 'failed'
                ? undefined
                : { from: '#108ee9', to: '#87d068' }
            }
          />
        </Space>
      </Card>

      {deployment.error && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message="Deployment failed"
          description={
            <>
              <div>{deployment.error}</div>
              <div style={{ marginTop: 8, fontSize: 12, color: '#666' }}>
                Expand the failed step below to see individual event
                logs. Click Retry on the step to re-run from that point.
              </div>
            </>
          }
        />
      )}

      <ResourceLinks resources={deployment.agentcore_resources as any} />

      <Card title="Pipeline Timeline">
        <Collapse
          accordion={false}
          // Default-open: the running step (so live events stream
          // into view) + any failed step (so the user sees the error
          // logs without having to hunt). Once a step succeeds, its
          // panel collapses again to keep the timeline scannable.
          defaultActiveKey={steps
            .filter((s) => s.status === 'running' || s.status === 'failed')
            .map((s) => s.name)}
          items={steps.map((s, idx) => ({
            key: s.name,
            label: (
              <Space style={{ width: '100%', justifyContent: 'space-between' }}>
                <Space>
                  <StatusIcon status={s.status} />
                  <Text strong>
                    {idx + 1}. {s.label}
                  </Text>
                  {s.durationMs != null && (
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {(s.durationMs / 1000).toFixed(2)}s
                    </Text>
                  )}
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {s.events.length} event{s.events.length === 1 ? '' : 's'}
                  </Text>
                </Space>
                {s.status === 'failed' && (
                  <Popconfirm
                    title={`Retry from step '${s.label}'?`}
                    onConfirm={(e) => { e?.stopPropagation?.(); handleRetry(s.name); }}
                    onCancel={(e) => e?.stopPropagation?.()}
                  >
                    <Button
                      size="small"
                      icon={<ReloadOutlined />}
                      onClick={(e) => e.stopPropagation()}
                      loading={retry.isPending}
                    >
                      Retry
                    </Button>
                  </Popconfirm>
                )}
              </Space>
            ),
            children: (
              <div>
                {s.events.length === 0 ? (
                  <Text type="secondary">No events yet.</Text>
                ) : (
                  s.events.map((ev) => <EventRow key={ev.sequence_num} ev={ev} />)
                )}
              </div>
            ),
          }))}
        />
      </Card>
    </div>
  );
}

export default DeploymentDetailPage;
