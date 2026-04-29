/**
 * PackageEscalationsCard — Phase 5.1c.
 *
 * Shows dept-admin escalations opened for THIS package (either by the
 * repair agent or the user). Renders nothing when there are none.
 *
 * Three states per row:
 *   - open         → yellow, "awaiting dept admin review"
 *   - acknowledged → blue,   "admin is working on it"
 *   - resolved     → green,  "resolved: <note>" + "Rebuild now" hint
 *   - dismissed    → gray,   "dismissed: <note>"
 *
 * Without this, when the repair agent bailed out with "all findings
 * require human intervention", the user was left staring at a dead
 * transcript with no way to see whether an admin ever picked it up.
 */
import React from 'react';
import {
  Alert, Button, Collapse, Space, Tag, Typography, message,
} from 'antd';
import {
  UserOutlined, ExportOutlined, BellOutlined, CheckCircleOutlined,
} from '@ant-design/icons';
import {
  usePackageEscalationsForPkg,
  useOpenEscalation,
  type EscalationReason,
  type PackageEscalation,
} from '@a2tw/api-client';

const { Text, Paragraph } = Typography;

const REASON_LABEL: Record<EscalationReason, string> = {
  not_approved: 'Skill not approved',
  not_live_in_dept: 'Skill not selected for dept',
  incomplete_definition: 'Skill definition incomplete',
  dept_unknown: 'Workspace has no department',
  user_submitted: 'User-submitted',
  other: 'Other',
};

const STATUS_TONE: Record<
  PackageEscalation['status'],
  'warning' | 'info' | 'success' | undefined
> = {
  open: 'warning',
  acknowledged: 'info',
  resolved: 'success',
  dismissed: undefined,
};

interface Props {
  pkgId: string;
  proposalId: string;
  workspaceId: string;
}

export default function PackageEscalationsCard({
  pkgId, proposalId, workspaceId,
}: Props) {
  const { data: escalations = [] } = usePackageEscalationsForPkg(pkgId);
  const openEsc = useOpenEscalation();

  // User-initiated escalation — useful when the repair agent succeeded
  // partially but the user still needs admin help on something the
  // agent couldn't classify. Kept minimal; the real auto-file path is
  // via the repair agent's own tool.
  const handleUserEscalate = async () => {
    try {
      const r = await openEsc.mutateAsync({
        pkgId, proposalId, workspaceId,
        reason: 'user_submitted',
        summary: 'Package review blocked — user asked dept admin for help.',
        suggestedAction: 'See the package review page for context.',
      });
      if (r.already_open) {
        message.info('An admin review is already open for this package.');
      } else {
        message.success('Escalation filed — your dept admin has been notified.');
      }
    } catch (err: any) {
      message.error(err?.response?.data?.detail || 'Could not open escalation');
    }
  };

  // When there are no escalations at all, render a tiny discreet
  // "Escalate" button under the header area. We don't want to force a
  // banner into the no-findings-happy-path view.
  if (escalations.length === 0) {
    return (
      <div style={{ margin: '4px 16px', textAlign: 'right' }}>
        <Button
          size="small"
          type="text"
          icon={<UserOutlined />}
          onClick={handleUserEscalate}
          loading={openEsc.isPending}
        >
          Escalate to dept admin
        </Button>
      </div>
    );
  }

  return (
    <div style={{ margin: '0 16px 8px' }}>
      {escalations.map((e) => (
        <Alert
          key={e.id}
          type={STATUS_TONE[e.status]}
          showIcon
          icon={
            e.status === 'resolved' ? (
              <CheckCircleOutlined />
            ) : (
              <BellOutlined />
            )
          }
          style={{ marginBottom: 8 }}
          message={
            <Space wrap>
              <Text strong>
                {e.status === 'open'
                  ? 'Awaiting dept admin review'
                  : e.status === 'acknowledged'
                    ? 'Dept admin is reviewing'
                    : e.status === 'resolved'
                      ? 'Dept admin resolved'
                      : 'Dept admin dismissed'}
              </Text>
              <Tag color="geekblue">{REASON_LABEL[e.reason] ?? e.reason}</Tag>
              {e.opened_by_agent ? (
                <Tag>auto-filed by repair agent</Tag>
              ) : (
                <Tag>user-filed</Tag>
              )}
              <Text type="secondary" style={{ fontSize: 11 }}>
                {new Date(e.created_at).toLocaleString()}
              </Text>
            </Space>
          }
          description={
            <div style={{ marginTop: 4 }}>
              <Paragraph style={{ marginBottom: 4, fontSize: 12 }}>
                {e.summary}
              </Paragraph>
              {e.suggested_action && (
                <Paragraph
                  style={{ marginBottom: 4, fontSize: 12 }}
                  type="secondary"
                >
                  <ExportOutlined /> Suggested: {e.suggested_action}
                </Paragraph>
              )}
              {e.resolution_note && (
                <Paragraph style={{ marginBottom: 4, fontSize: 12 }}>
                  <Text strong>Resolution:</Text> {e.resolution_note}
                </Paragraph>
              )}
              {e.status === 'resolved' && (
                <Text type="secondary" style={{ fontSize: 12 }}>
                  Rebuild the package to pick up the admin's change.
                </Text>
              )}
              {Array.isArray(e.residual_findings) &&
                e.residual_findings.length > 0 && (
                  <Collapse
                    ghost
                    size="small"
                    style={{ marginTop: 4 }}
                    items={[{
                      key: 'findings',
                      label: (
                        <Text type="secondary" style={{ fontSize: 12 }}>
                          Underlying findings ({e.residual_findings.length})
                        </Text>
                      ),
                      children: (
                        <pre
                          style={{
                            fontSize: 11,
                            margin: 0,
                            whiteSpace: 'pre-wrap',
                          }}
                        >
                          {JSON.stringify(e.residual_findings, null, 2)}
                        </pre>
                      ),
                    }]}
                  />
                )}
            </div>
          }
        />
      ))}
    </div>
  );
}
