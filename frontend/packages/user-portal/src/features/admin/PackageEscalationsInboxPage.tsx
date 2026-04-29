/**
 * PackageEscalationsInboxPage — Phase 5.1c dept-admin view.
 *
 * Global view of open/acknowledged/resolved escalations filed by the
 * repair agent (or users) against deployment packages. Complements the
 * per-package card on PackageReviewPage — admins need a way to
 * discover what's awaiting them without knowing specific pkg_ids.
 *
 * Scope rules (enforced server-side but mirrored in the UI):
 *   - superadmin  (role_level=0): sees all departments
 *   - dept_admin  (role_level=1): sees own department only
 *   - user        (role_level≥2): redirected — this route is gated
 *
 * Three actions per row:
 *   - Acknowledge: "I'm looking into this" — row turns blue, stays visible
 *   - Resolve: admin did the action (approved skill, added to dept, etc.)
 *   - Dismiss: not actionable / out of scope
 */
import React, { useMemo, useState } from 'react';
import {
  Alert, Button, Modal, Input, Radio, Space, Table, Tabs, Tag, Tooltip,
  Typography, message, Empty,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  CheckCircleOutlined, EyeOutlined, StopOutlined, InfoCircleOutlined,
  CheckOutlined,
} from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { PageHeader } from '@a2tw/design-system';
import {
  useEscalationQueue,
  useResolveEscalation,
  type EscalationReason,
  type EscalationStatus,
  type PackageEscalation,
} from '@a2tw/api-client';
import { useAppStore } from '../../app/store';

const { Text, Paragraph } = Typography;

const REASON_LABEL: Record<EscalationReason, string> = {
  not_approved: 'Skill not approved',
  not_live_in_dept: 'Skill not selected for dept',
  incomplete_definition: 'Skill definition incomplete',
  dept_unknown: 'Workspace has no department',
  user_submitted: 'User-submitted',
  other: 'Other',
};

const REASON_TONE: Record<EscalationReason, string> = {
  not_approved: 'orange',
  not_live_in_dept: 'volcano',
  incomplete_definition: 'red',
  dept_unknown: 'magenta',
  user_submitted: 'blue',
  other: 'default',
};

type TabKey = 'open' | 'acknowledged' | 'resolved' | 'all';

export default function PackageEscalationsInboxPage() {
  const user = useAppStore((s) => s.user);
  const navigate = useNavigate();
  const isSuperadmin = (user?.role_level ?? 99) === 0;
  const isDeptAdmin = (user?.role_level ?? 99) === 1;

  const [activeTab, setActiveTab] = useState<TabKey>('open');
  const [deptFilter, setDeptFilter] = useState<string | undefined>(undefined);
  const [resolveModalFor, setResolveModalFor] =
    useState<PackageEscalation | null>(null);
  const [resolveNote, setResolveNote] = useState('');
  const [resolveKind, setResolveKind] =
    useState<Exclude<EscalationStatus, 'open'>>('resolved');

  // The backend queue endpoint respects role_level (superadmin sees all,
  // dept_admin is auto-scoped). We only pass ``department`` explicitly
  // when superadmin uses the dept dropdown.
  const statusFilter: EscalationStatus | undefined =
    activeTab === 'all' ? undefined : activeTab;
  const query = useEscalationQueue({
    statusFilter,
    department: isSuperadmin ? deptFilter : undefined,
  });
  const resolve = useResolveEscalation();

  // Aggregate counts for the tab labels — gives admins a glanceable
  // sense of queue depth without opening each tab.
  const counts = useMemo(() => {
    const rows = query.data ?? [];
    return {
      open: rows.filter((r) => r.status === 'open').length,
      acknowledged: rows.filter((r) => r.status === 'acknowledged').length,
      resolved: rows.filter(
        (r) => r.status === 'resolved' || r.status === 'dismissed',
      ).length,
      all: rows.length,
    };
  }, [query.data]);

  const handleAcknowledge = async (row: PackageEscalation) => {
    try {
      await resolve.mutateAsync({
        escalationId: row.id,
        status: 'acknowledged',
      });
      message.success('Marked as acknowledged.');
    } catch (err: any) {
      message.error(err?.response?.data?.detail || 'Action failed');
    }
  };

  const handleResolveOpen = (
    row: PackageEscalation,
    kind: Exclude<EscalationStatus, 'open'>,
  ) => {
    setResolveModalFor(row);
    setResolveKind(kind);
    setResolveNote('');
  };

  const handleResolveSubmit = async () => {
    if (!resolveModalFor) return;
    try {
      await resolve.mutateAsync({
        escalationId: resolveModalFor.id,
        status: resolveKind,
        resolutionNote: resolveNote.trim() || undefined,
      });
      message.success(
        resolveKind === 'dismissed'
          ? 'Escalation dismissed.'
          : 'Escalation resolved.',
      );
      setResolveModalFor(null);
      setResolveNote('');
    } catch (err: any) {
      message.error(err?.response?.data?.detail || 'Action failed');
    }
  };

  const columns: ColumnsType<PackageEscalation> = [
    {
      title: 'Reason',
      dataIndex: 'reason',
      width: 190,
      render: (_: any, row) => (
        <Space direction="vertical" size={2}>
          <Tag color={REASON_TONE[row.reason] ?? 'default'}>
            {REASON_LABEL[row.reason] ?? row.reason}
          </Tag>
          {row.opened_by_agent ? (
            <Text type="secondary" style={{ fontSize: 11 }}>
              auto-filed
            </Text>
          ) : (
            <Text type="secondary" style={{ fontSize: 11 }}>
              user-filed
            </Text>
          )}
        </Space>
      ),
      filters: Object.entries(REASON_LABEL).map(([v, l]) => ({
        text: l,
        value: v,
      })),
      onFilter: (value, row) => row.reason === value,
    },
    {
      title: 'Summary',
      dataIndex: 'summary',
      render: (_: any, row) => (
        <div>
          <Paragraph style={{ marginBottom: 2, fontSize: 13 }}>
            {row.summary}
          </Paragraph>
          {row.suggested_action && (
            <Text type="secondary" style={{ fontSize: 12 }}>
              <InfoCircleOutlined style={{ marginRight: 4 }} />
              {row.suggested_action}
            </Text>
          )}
        </div>
      ),
    },
    {
      title: 'Package',
      dataIndex: 'pkg_id',
      width: 130,
      render: (_: any, row) => (
        <Tooltip title="Open package review">
          <Button
            type="link"
            size="small"
            onClick={() =>
              navigate(
                `/workspaces/${row.workspace_id}/packages/${row.pkg_id}`,
              )
            }
            style={{ padding: 0, fontFamily: 'monospace', fontSize: 12 }}
          >
            {row.pkg_id.slice(0, 8)}
            <EyeOutlined style={{ marginLeft: 4 }} />
          </Button>
        </Tooltip>
      ),
    },
    {
      title: 'Department',
      dataIndex: 'department',
      width: 120,
      render: (v: string | null) =>
        v ? <Tag>{v}</Tag> : <Text type="secondary">—</Text>,
    },
    {
      title: 'Opened',
      dataIndex: 'created_at',
      width: 160,
      sorter: (a, b) =>
        new Date(a.created_at).getTime() - new Date(b.created_at).getTime(),
      defaultSortOrder: 'descend',
      render: (v: string) => new Date(v).toLocaleString(),
    },
    {
      title: 'Status',
      dataIndex: 'status',
      width: 120,
      render: (_: any, row) => {
        if (row.status === 'open') {
          return <Tag color="warning">open</Tag>;
        }
        if (row.status === 'acknowledged') {
          return <Tag color="processing">acknowledged</Tag>;
        }
        if (row.status === 'resolved') {
          return (
            <Tooltip title={row.resolution_note ?? ''}>
              <Tag color="success">resolved</Tag>
            </Tooltip>
          );
        }
        return (
          <Tooltip title={row.resolution_note ?? ''}>
            <Tag>dismissed</Tag>
          </Tooltip>
        );
      },
    },
    {
      title: 'Actions',
      key: 'actions',
      width: 250,
      render: (_: any, row) => {
        if (row.status !== 'open' && row.status !== 'acknowledged') {
          return (
            <Text type="secondary" style={{ fontSize: 12 }}>
              {row.resolved_at
                ? `by ${row.resolved_by?.slice(0, 8) ?? '?'} · ${new Date(row.resolved_at).toLocaleDateString()}`
                : '—'}
            </Text>
          );
        }
        return (
          <Space size={4}>
            {row.status === 'open' && (
              <Button
                size="small"
                icon={<EyeOutlined />}
                onClick={() => handleAcknowledge(row)}
                loading={resolve.isPending}
              >
                Ack
              </Button>
            )}
            <Button
              size="small"
              type="primary"
              icon={<CheckOutlined />}
              onClick={() => handleResolveOpen(row, 'resolved')}
            >
              Resolve
            </Button>
            <Button
              size="small"
              danger
              icon={<StopOutlined />}
              onClick={() => handleResolveOpen(row, 'dismissed')}
            >
              Dismiss
            </Button>
          </Space>
        );
      },
    },
  ];

  if (!isSuperadmin && !isDeptAdmin) {
    return (
      <div style={{ padding: 24 }}>
        <Alert
          type="error"
          message="Admin access required"
          description="Contact your department admin to access this page."
          showIcon
        />
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="Package Escalations"
        subtitle={
          isSuperadmin
            ? 'Cross-department repair escalations awaiting admin action'
            : `Engineering — repair escalations awaiting your review`
        }
        breadcrumbs={[
          { title: 'Admin', href: '/admin/dashboard' },
          { title: 'Escalations' },
        ]}
      />

      <Tabs
        activeKey={activeTab}
        onChange={(k) => setActiveTab(k as TabKey)}
        items={[
          { key: 'open', label: `Open (${counts.open})` },
          {
            key: 'acknowledged',
            label: `Acknowledged (${counts.acknowledged})`,
          },
          { key: 'resolved', label: `Closed (${counts.resolved})` },
          { key: 'all', label: `All (${counts.all})` },
        ]}
      />

      {isSuperadmin && (
        <div style={{ marginBottom: 12 }}>
          <Space>
            <Text type="secondary" style={{ fontSize: 12 }}>
              Department:
            </Text>
            <Radio.Group
              size="small"
              value={deptFilter ?? 'all'}
              onChange={(e) =>
                setDeptFilter(
                  e.target.value === 'all' ? undefined : e.target.value,
                )
              }
            >
              <Radio.Button value="all">All</Radio.Button>
              <Radio.Button value="Engineering">Engineering</Radio.Button>
              <Radio.Button value="Marketing">Marketing</Radio.Button>
              <Radio.Button value="Operations">Operations</Radio.Button>
            </Radio.Group>
          </Space>
        </div>
      )}

      <Table<PackageEscalation>
        rowKey="id"
        columns={columns}
        dataSource={query.data ?? []}
        loading={query.isLoading}
        size="small"
        pagination={{ pageSize: 25, showSizeChanger: false }}
        locale={{
          emptyText: (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description="No escalations in this view"
            />
          ),
        }}
        expandable={{
          expandedRowRender: (row) => (
            <div style={{ padding: '8px 16px', fontSize: 12 }}>
              {Array.isArray(row.residual_findings) &&
              row.residual_findings.length > 0 ? (
                <pre
                  style={{
                    margin: 0,
                    fontSize: 11,
                    whiteSpace: 'pre-wrap',
                    maxHeight: 300,
                    overflowY: 'auto',
                  }}
                >
                  {JSON.stringify(row.residual_findings, null, 2)}
                </pre>
              ) : (
                <Text type="secondary">No structured findings attached.</Text>
              )}
            </div>
          ),
          rowExpandable: (row) =>
            Array.isArray(row.residual_findings) &&
            row.residual_findings.length > 0,
        }}
      />

      <Modal
        open={!!resolveModalFor}
        title={
          resolveKind === 'resolved'
            ? 'Resolve escalation'
            : 'Dismiss escalation'
        }
        onCancel={() => setResolveModalFor(null)}
        onOk={handleResolveSubmit}
        okText={resolveKind === 'resolved' ? 'Mark resolved' : 'Dismiss'}
        okButtonProps={{
          danger: resolveKind === 'dismissed',
          loading: resolve.isPending,
        }}
      >
        {resolveModalFor && (
          <>
            <Paragraph>
              <Tag color={REASON_TONE[resolveModalFor.reason]}>
                {REASON_LABEL[resolveModalFor.reason]}
              </Tag>
            </Paragraph>
            <Paragraph style={{ marginBottom: 12 }}>
              {resolveModalFor.summary}
            </Paragraph>
            {resolveKind === 'resolved' && (
              <Alert
                type="info"
                showIcon
                style={{ marginBottom: 12 }}
                message={
                  <Text style={{ fontSize: 12 }}>
                    The package owner will see your resolution note and a
                    "Rebuild now" hint on the package review page.
                  </Text>
                }
              />
            )}
            <Input.TextArea
              placeholder={
                resolveKind === 'resolved'
                  ? 'What action did you take? e.g., "Approved skill pdf for dept Engineering."'
                  : 'Why is this being dismissed?'
              }
              value={resolveNote}
              onChange={(e) => setResolveNote(e.target.value)}
              rows={3}
              maxLength={500}
              showCount
            />
          </>
        )}
      </Modal>
    </div>
  );
}
