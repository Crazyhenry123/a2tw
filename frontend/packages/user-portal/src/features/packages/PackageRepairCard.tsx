/**
 * PackageRepairCard — Phase 5.2b.
 *
 * Surfaces manifest findings + "Ask expert to fix" button on the
 * package review page. When the user clicks it, a POST /repair
 * enqueues a background job; the card flips to a live progress
 * state polled from GET /repair/{id} until the job terminates.
 *
 * Layout lives in a collapsible section above the file tree so it
 * doesn't fight the editor for vertical space. Renders nothing when
 * the package has no findings and no active repair job — the common
 * clean-build case.
 */

import React, { useEffect, useMemo, useState } from 'react';
import {
  Alert, Button, Collapse, Progress, Space, Steps, Tag, Typography,
  message,
} from 'antd';
import {
  ThunderboltOutlined, CheckCircleTwoTone, WarningOutlined,
  RobotOutlined, InfoCircleOutlined,
} from '@ant-design/icons';
import axios from 'axios';
import {
  useEnqueueRepairJob,
  useRepairJob,
  type PackageManifest,
  type RepairJob,
  type RepairJobStatus,
} from '@a2tw/api-client';

const { Text } = Typography;

// Keep progress keys in sync with ``package_repair._advance_world`` in
// services/system_generator. Users see these labels; unknown steps fall
// through to a generic row so new backend states still render.
const REPAIR_STEP_LABELS: Record<string, string> = {
  started: 'Booting repair agent',
  start: 'Analyzing findings',
  iteration_start: 'Agent iteration started',
  iteration_end: 'Agent iteration finished',
  handoff_to_adjudicator: 'Handing off to Opus adjudicator',
  max_iterations: 'Stopped — max iterations reached',
  all_resolved: 'All findings resolved',
  agent_error: 'Agent error',
  escalated: 'Escalated to human',
};

function _label(step?: string): string {
  if (!step) return 'Working…';
  return REPAIR_STEP_LABELS[step] ?? step;
}

function _isTerminal(status: RepairJobStatus | undefined): boolean {
  return status === 'succeeded' || status === 'failed' || status === 'cancelled';
}

// Shape mirrored from VerificationProbe — kept local to avoid a
// circular dependency on the package page's types.
interface VerifyFailureHint {
  name: string;
  exit_code: number;
  stderr?: string;
  stdout?: string;
}

interface PackageRepairCardProps {
  pkgId: string;
  manifest: PackageManifest;
  // Called once when the repair job reaches a terminal state (succeeded,
  // failed, cancelled). The card does NOT memoize this internally — if
  // the parent passes an inline closure that captures changing state,
  // memoize with ``useCallback`` to avoid identity churn.
  onFinished?: () => void;
  // Failing sandbox probes from latest verification. When present with
  // no manifest findings, we still render the "Ask expert to fix" CTA
  // — the repair agent can address runtime errors too, not just
  // build-time skill/validator errors.
  verificationFailures?: VerifyFailureHint[];
}

export default function PackageRepairCard({
  pkgId, manifest, onFinished, verificationFailures,
}: PackageRepairCardProps) {
  const skillErrs = manifest.skill_authorization_errors ?? [];
  const validatorErrs = manifest.validation_errors ?? [];
  const verifyErrs = verificationFailures ?? [];
  const hasFindings =
    skillErrs.length > 0 || validatorErrs.length > 0 || verifyErrs.length > 0;

  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const enqueue = useEnqueueRepairJob();

  // Poll while an active job is pending. ``useRepairJob`` stops polling
  // automatically once status becomes terminal.
  const jobQuery = useRepairJob(pkgId, activeJobId ?? undefined, {
    enabled: !!activeJobId,
  });
  const job: RepairJob | undefined = jobQuery.data;
  const jobTerminal = _isTerminal(job?.status);

  // Fire the "finished" side-effect exactly once per job transition.
  // Separate from the render path so we can do side effects (refetch
  // package, toast, callback) without polluting the pure UI branch.
  useEffect(() => {
    if (!job || !jobTerminal) return;
    if (job.status === 'succeeded') {
      message.success(
        `Repair succeeded after ${job.outcome?.iterations ?? 0} iteration(s).`,
      );
    } else if (job.status === 'failed') {
      message.warning(
        job.outcome?.stopped_reason
          ?? 'Repair did not resolve all findings. Review transcript.',
      );
    }
    onFinished?.();
    // Don't re-fire on re-render — only when job terminates or its ID changes.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeJobId, job?.status]);

  const handleStart = async () => {
    // Belt-and-suspenders: the button is already disabled via the
    // ``loading`` prop while pending, but guard here too in case a
    // double-click fires before React re-renders.
    if (enqueue.isPending) return;
    try {
      const resp = await enqueue.mutateAsync(pkgId);
      setActiveJobId(resp.repair_job_id);
      message.info('Expert agent is now working on the findings.');
    } catch (err: unknown) {
      const detail = axios.isAxiosError(err)
        ? ((err.response?.data as { detail?: string } | undefined)?.detail
            ?? err.message)
        : 'Could not start repair';
      message.error(detail);
    }
  };

  // Don't render anything when the package is clean and no job has ever
  // been started — avoids cluttering the UI for the healthy-build path.
  if (!hasFindings && !activeJobId) return null;

  // Running-job view takes priority over the findings list so the user
  // always sees current progress if a repair is in flight.
  if (activeJobId && job && !jobTerminal) {
    return (
      <RunningJobView
        job={job}
        findingsCount={
          skillErrs.length + validatorErrs.length + verifyErrs.length
        }
      />
    );
  }

  if (activeJobId && job && jobTerminal) {
    return (
      <TerminalJobView
        job={job}
        onDismiss={() => setActiveJobId(null)}
        onRetry={async () => {
          // Clear the prior job's terminal card so the progress view
          // can take over when the new one picks up. ``handleStart``
          // enqueues a fresh repair_job row on the same package.
          setActiveJobId(null);
          await handleStart();
        }}
        retryStarting={enqueue.isPending}
      />
    );
  }

  // Default: "you have findings" → CTA to start a repair.
  return (
    <FindingsListView
      skillErrs={skillErrs}
      validatorErrs={validatorErrs}
      verifyErrs={verifyErrs}
      onStart={handleStart}
      starting={enqueue.isPending}
    />
  );
}

// ── Sub-views ──

function FindingsListView({
  skillErrs, validatorErrs, verifyErrs, onStart, starting,
}: {
  skillErrs: PackageManifest['skill_authorization_errors'];
  validatorErrs: PackageManifest['validation_errors'];
  verifyErrs: VerifyFailureHint[];
  onStart: () => void;
  starting: boolean;
}) {
  const total =
    (skillErrs?.length ?? 0)
    + (validatorErrs?.length ?? 0)
    + verifyErrs.length;
  return (
    <Alert
      type="warning"
      showIcon
      icon={<WarningOutlined />}
      style={{ margin: '8px 16px' }}
      message={
        <Space>
          <Text strong>{total} finding(s) from the build</Text>
          <Tag color="orange">package will not deploy until resolved</Tag>
        </Space>
      }
      description={
        <div style={{ marginTop: 8 }}>
          <Collapse
            ghost
            size="small"
            items={[
              {
                key: 'findings',
                label: 'View findings',
                children: (
                  <Space direction="vertical" size={4} style={{ width: '100%' }}>
                    {skillErrs?.map((e, i) => (
                      <div key={`s${i}`} style={{ fontSize: 12 }}>
                        <Tag color="red">skill</Tag>
                        <Text code>{e.skill_ref}</Text>
                        <Text type="secondary"> — {e.reason}</Text>
                        {e.hint && (
                          <Text
                            type="secondary"
                            style={{ fontSize: 11, display: 'block', marginLeft: 60 }}
                          >
                            <InfoCircleOutlined style={{ marginRight: 4 }} />
                            {e.hint}
                          </Text>
                        )}
                      </div>
                    ))}
                    {validatorErrs?.map((e, i) => (
                      <div key={`v${i}`} style={{ fontSize: 12 }}>
                        <Tag color="volcano">validator</Tag>
                        <Text code>{e.path}</Text>
                        {e.line != null && (
                          <Text type="secondary">:{e.line}</Text>
                        )}
                        <Text type="secondary"> — {e.message}</Text>
                      </div>
                    ))}
                    {verifyErrs.map((e, i) => {
                      const head = (e.stderr || e.stdout || '').split('\n')
                        .find((ln) => ln.trim().length > 0) || '(no output)';
                      return (
                        <div key={`ver${i}`} style={{ fontSize: 12 }}>
                          <Tag color="red">sandbox</Tag>
                          <Text code>{e.name}</Text>
                          <Text type="secondary">
                            {' '}· exit {e.exit_code} — {head.slice(0, 160)}
                          </Text>
                        </div>
                      );
                    })}
                  </Space>
                ),
              },
            ]}
          />
          <div style={{ marginTop: 12 }}>
            <Button
              type="primary"
              icon={<RobotOutlined />}
              onClick={onStart}
              loading={starting}
            >
              Ask expert to fix
            </Button>
            <Text type="secondary" style={{ fontSize: 11, marginLeft: 12 }}>
              Runs in the background — you'll see live progress below.
              Estimated cost: under $0.50.
            </Text>
          </div>
        </div>
      }
    />
  );
}

function RunningJobView({ job, findingsCount }: {
  job: RepairJob;
  findingsCount: number;
}) {
  const step = job.progress?.step;
  const iter = (job.progress?.iteration as number | undefined) ?? 0;
  const total = (job.progress?.total as number | undefined) ?? findingsCount;
  const usd = (job.progress?.usd_so_far as number | undefined) ?? 0;

  // Sonnet usually finishes within 3 iterations; bar fills proportionally
  // with a floor so users see movement even on iteration 1.
  const pct = Math.max(
    10,
    Math.min(95, Math.round((iter / 3) * 85) + 10),
  );

  // Simple step list driven from transcript keys we've seen or may see.
  // We don't reorder past steps — they're presented chronologically.
  const transcript = useMemo(
    () => job.outcome?.transcript ?? [],
    [job.outcome?.transcript],
  );

  return (
    <Alert
      type="info"
      showIcon
      icon={<ThunderboltOutlined spin />}
      style={{ margin: '8px 16px' }}
      message={
        <Space>
          <Text strong>Expert agent is working on {total} finding(s)</Text>
          <Tag color="blue">{job.status}</Tag>
          {(job.progress?.model as string | undefined) && (
            <Tag>{String(job.progress.model).replace(/^us\.anthropic\./, '')}</Tag>
          )}
        </Space>
      }
      description={
        <div style={{ marginTop: 8 }}>
          <Progress percent={pct} status="active" showInfo={false} />
          <div style={{ marginTop: 4 }}>
            <Text style={{ fontSize: 12 }}>{_label(step)}</Text>
            {iter > 0 && (
              <Text type="secondary" style={{ fontSize: 12, marginLeft: 8 }}>
                · iteration {iter}
              </Text>
            )}
            {usd > 0 && (
              <Text type="secondary" style={{ fontSize: 12, marginLeft: 8 }}>
                · ${usd.toFixed(3)} so far
              </Text>
            )}
          </div>
          {transcript.length > 0 && (
            <Collapse
              ghost
              size="small"
              style={{ marginTop: 8 }}
              items={[
                {
                  key: 't',
                  label: `Transcript (${transcript.length})`,
                  children: (
                    <Steps
                      direction="vertical"
                      size="small"
                      current={transcript.length - 1}
                      items={transcript.map((t, i) => ({
                        key: i,
                        title: _label(t.step),
                      }))}
                    />
                  ),
                },
              ]}
            />
          )}
        </div>
      }
    />
  );
}

function TerminalJobView({ job, onDismiss, onRetry, retryStarting }: {
  job: RepairJob;
  onDismiss: () => void;
  onRetry?: () => void;
  retryStarting?: boolean;
}) {
  const success = job.status === 'succeeded';
  const remaining = job.outcome?.final_findings?.length ?? 0;
  const iterations = job.outcome?.iterations ?? 0;
  const usd = job.outcome?.budget_spent?.usd ?? 0;
  const reason = job.outcome?.stopped_reason;
  const transcript = job.outcome?.transcript ?? [];
  // "Try again" only makes sense when the repair genuinely stopped
  // early (iteration cap, plateau, agent error). When the agent
  // declared all findings unfixable-by-humans-only, another pass
  // won't help — keep the button hidden so the user isn't nudged
  // toward pointless retries.
  const canRetry =
    !success
    && !!onRetry
    && (reason?.includes('MAX_REPAIR_ITERATIONS')
        || reason?.includes('plateau')
        || reason?.startsWith('agent error')
        || false);

  return (
    <Alert
      type={success ? 'success' : 'warning'}
      showIcon
      icon={success ? <CheckCircleTwoTone twoToneColor="#52c41a" /> : <WarningOutlined />}
      style={{ margin: '8px 16px' }}
      closable
      onClose={onDismiss}
      message={
        <Space>
          <Text strong>
            {success
              ? 'Repair succeeded'
              : 'Repair finished without resolving all findings'}
          </Text>
          <Tag color={success ? 'green' : 'orange'}>{job.status}</Tag>
        </Space>
      }
      description={
        <div style={{ marginTop: 4 }}>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {iterations} iteration(s)
            {usd > 0 && ` · $${usd.toFixed(3)}`}
            {remaining > 0 && ` · ${remaining} finding(s) remaining`}
          </Text>
          {reason && !success && (
            <div style={{ marginTop: 6 }}>
              <Text style={{ fontSize: 12 }}>{reason}</Text>
            </div>
          )}
          {canRetry && (
            <div style={{ marginTop: 10 }}>
              <Button
                type="primary"
                size="small"
                icon={<RobotOutlined />}
                loading={retryStarting}
                onClick={onRetry}
              >
                Try again (fresh repair run)
              </Button>
              <Text type="secondary" style={{ fontSize: 11, marginLeft: 8 }}>
                Starts a new attempt from the current package. The
                agent begins with Sonnet again and may escalate to
                Opus — independent iteration budget.
              </Text>
            </div>
          )}
          {transcript.length > 0 && (
            <Collapse
              ghost
              size="small"
              style={{ marginTop: 8 }}
              items={[
                {
                  key: 't',
                  label: `Transcript (${transcript.length})`,
                  children: (
                    <Steps
                      direction="vertical"
                      size="small"
                      current={transcript.length - 1}
                      status={success ? 'finish' : 'error'}
                      items={transcript.map((t, i) => ({
                        key: i,
                        title: _label(t.step),
                      }))}
                    />
                  ),
                },
              ]}
            />
          )}
        </div>
      }
    />
  );
}
