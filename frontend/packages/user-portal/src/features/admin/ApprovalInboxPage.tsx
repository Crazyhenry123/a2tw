import React, { useMemo, useState } from 'react';
import {
  Table,
  Button,
  Tabs,
  Collapse,
  Radio,
  Tag,
  Modal,
  Input,
  Descriptions,
  Typography,
  Spin,
  message,
} from 'antd';
import { CheckOutlined, CloseOutlined, CodeOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import {
  useSkills,
  useSkillMarketplace,
  useTools,
  useToolMarketplace,
  apiClient,
} from '@a2tw/api-client';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';

const { Text, Paragraph } = Typography;

type ItemKind = 'tool' | 'skill' | 'dept-tool';
type ItemStatus = 'pending' | 'approved' | 'rejected';

interface InboxItem {
  id: string;
  kind: ItemKind;
  name: string;
  owner: string;
  category?: string;
  subtype?: string;
  status: ItemStatus;
  createdAt?: string;
  original: any;
}

interface DeptToolApproval {
  request_id: string;
  tool: {
    id: string;
    department: string;
    tool_name: string;
    display_name: string;
    description: string;
    implementation_type: string;
    lambda_arn: string | null;
    lambda_source_s3_key: string | null;
    input_schema: any;
    output_schema: any;
    status: string;
  };
  requested_by: string;
  reason: string | null;
  submission_notes: string | null;
  status: string;
  review_comment: string | null;
  reviewer_id: string | null;
  created_at: string;
  reviewed_at: string | null;
}

const reviewCardStyle: React.CSSProperties = {
  background: '#fff',
  border: '1px solid #f0f0f0',
  borderRadius: 6,
  padding: 16,
  marginBottom: 10,
};

const KIND_LABEL: Record<ItemKind, string> = {
  tool: 'Tool',
  skill: 'Skill',
  'dept-tool': 'Dept Tool',
};
const KIND_COLOR: Record<ItemKind, string> = {
  tool: 'blue',
  skill: 'geekblue',
  'dept-tool': 'purple',
};

function normalizeStatus(raw: string | undefined | null): ItemStatus {
  const s = (raw ?? '').toLowerCase();
  if (s === 'approved' || s === 'active') return 'approved';
  if (s === 'rejected') return 'rejected';
  return 'pending';
}

/**
 * Dept-tool approval requests only return Pending in current API surface —
 * approved/rejected rows disappear from the inbox and live in the dept
 * admin's own list. That's fine for this page: Pending is the only bucket
 * that will contain dept-tool rows here.
 */
function useDeptToolPending() {
  return useQuery<DeptToolApproval[]>({
    queryKey: ['admin', 'dept-tool-approvals', 'pending'],
    queryFn: () =>
      apiClient
        .get<DeptToolApproval[]>('/api/v1/admin/dept-tool-approvals', {
          params: { status: 'pending' },
        })
        .then((r) => r.data),
  });
}

function ApprovalInboxPage() {
  const { data: toolsOwn, isLoading: toolsOwnLoading } = useTools({ limit: 200 });
  const { data: toolsMarket, isLoading: toolsMarketLoading } = useToolMarketplace({ limit: 200 });
  const { data: skillsOwn, isLoading: skillsOwnLoading } = useSkills({ limit: 200 });
  const { data: skillsMarket, isLoading: skillsMarketLoading } = useSkillMarketplace();
  const { data: deptPending, isLoading: deptLoading } = useDeptToolPending();

  const isLoading =
    toolsOwnLoading ||
    toolsMarketLoading ||
    skillsOwnLoading ||
    skillsMarketLoading ||
    deptLoading;

  const qc = useQueryClient();
  const [kindFilter, setKindFilter] = useState<'all' | ItemKind>('all');
  const [rejectTarget, setRejectTarget] = useState<InboxItem | null>(null);
  const [rejectReason, setRejectReason] = useState('');
  const [deptDetail, setDeptDetail] = useState<DeptToolApproval | null>(null);

  const items = useMemo<InboxItem[]>(() => {
    const out: InboxItem[] = [];
    const seen = new Set<string>();

    const addTool = (t: any) => {
      const key = `tool:${t.id}`;
      if (seen.has(key)) return;
      seen.add(key);
      out.push({
        id: t.id,
        kind: 'tool',
        name: t.name,
        owner: t.owner_id ?? '',
        category: t.category,
        subtype: t.tool_type,
        status: normalizeStatus(t.status),
        createdAt: t.created_at,
        original: t,
      });
    };
    const addSkill = (s: any) => {
      const key = `skill:${s.id}`;
      if (seen.has(key)) return;
      seen.add(key);
      out.push({
        id: s.id,
        kind: 'skill',
        name: s.name,
        owner: s.owner_id ?? '',
        category: s.category,
        subtype: s.skill_type,
        status: normalizeStatus(s.status),
        createdAt: s.created_at,
        original: s,
      });
    };

    for (const t of toolsOwn?.items ?? []) addTool(t);
    for (const t of toolsMarket?.items ?? []) addTool(t);
    for (const s of skillsOwn?.items ?? []) addSkill(s);
    for (const s of skillsMarket?.items ?? []) addSkill(s);

    for (const r of deptPending ?? []) {
      out.push({
        id: r.request_id,
        kind: 'dept-tool',
        name: r.tool.display_name,
        owner: r.requested_by,
        category: r.tool.department,
        subtype: r.tool.implementation_type,
        status: 'pending',
        createdAt: r.created_at,
        original: r,
      });
    }

    return out;
  }, [toolsOwn, toolsMarket, skillsOwn, skillsMarket, deptPending]);

  const counts = useMemo(() => {
    const c: Record<ItemStatus, Record<ItemKind | 'all', number>> = {
      pending: { tool: 0, skill: 0, 'dept-tool': 0, all: 0 },
      approved: { tool: 0, skill: 0, 'dept-tool': 0, all: 0 },
      rejected: { tool: 0, skill: 0, 'dept-tool': 0, all: 0 },
    };
    for (const it of items) {
      c[it.status][it.kind]++;
      c[it.status].all++;
    }
    return c;
  }, [items]);

  const filtered = useMemo(
    () => (kindFilter === 'all' ? items : items.filter((i) => i.kind === kindFilter)),
    [items, kindFilter],
  );

  const approveTool = useMutation({
    mutationFn: (id: string) =>
      apiClient.post(`/api/v1/tools/${id}/approve`, { comment: 'Approved' }).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['tools'] }),
  });
  const rejectTool = useMutation({
    mutationFn: ({ id, comment }: { id: string; comment: string }) =>
      apiClient
        .post(`/api/v1/tools/${id}/reject`, { action: 'reject', comment })
        .then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['tools'] }),
  });
  const approveSkill = useMutation({
    mutationFn: (id: string) =>
      apiClient.post(`/api/v1/skills/${id}/approve`, { comment: 'Approved' }).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['skills'] }),
  });
  const rejectSkill = useMutation({
    mutationFn: ({ id, comment }: { id: string; comment: string }) =>
      apiClient
        .post(`/api/v1/skills/${id}/reject`, { action: 'reject', comment })
        .then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['skills'] }),
  });
  const approveDept = useMutation({
    mutationFn: (requestId: string) =>
      apiClient
        .post(`/api/v1/admin/dept-tool-approvals/${requestId}/approve`, {})
        .then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'dept-tool-approvals'] });
      qc.invalidateQueries({ queryKey: ['dept-tools'] });
    },
  });
  const rejectDept = useMutation({
    mutationFn: ({ id, comment }: { id: string; comment: string }) =>
      apiClient
        .post(`/api/v1/admin/dept-tool-approvals/${id}/reject`, { comment })
        .then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'dept-tool-approvals'] });
      qc.invalidateQueries({ queryKey: ['dept-tools'] });
    },
  });

  const approve = (it: InboxItem) => {
    if (it.kind === 'tool')
      approveTool.mutate(it.id, { onSuccess: () => message.success('Tool approved') });
    else if (it.kind === 'skill')
      approveSkill.mutate(it.id, { onSuccess: () => message.success('Skill approved') });
    else approveDept.mutate(it.id, { onSuccess: () => message.success('Dept tool approved') });
  };
  const submitReject = () => {
    if (!rejectTarget) return;
    const comment = rejectReason || 'Rejected';
    const it = rejectTarget;
    const done = () => {
      message.success(`${KIND_LABEL[it.kind]} rejected`);
      setRejectTarget(null);
      setRejectReason('');
    };
    if (it.kind === 'tool') rejectTool.mutate({ id: it.id, comment }, { onSuccess: done });
    else if (it.kind === 'skill') rejectSkill.mutate({ id: it.id, comment }, { onSuccess: done });
    else rejectDept.mutate({ id: it.id, comment }, { onSuccess: done });
  };

  const anyApprovePending =
    approveTool.isPending || approveSkill.isPending || approveDept.isPending;

  const renderPendingCards = (rows: InboxItem[]) => {
    if (rows.length === 0) {
      return (
        <div style={{ padding: 40, textAlign: 'center', color: '#9ca3af' }}>
          Nothing pending review.
        </div>
      );
    }
    return rows.map((it) => (
      <div key={`${it.kind}:${it.id}`} style={reviewCardStyle}>
        <div
          style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
              <Tag color={KIND_COLOR[it.kind]} style={{ margin: 0 }}>
                {KIND_LABEL[it.kind]}
              </Tag>
              <span style={{ fontWeight: 600, fontSize: 15 }}>{it.name}</span>
            </div>
            <div style={{ fontSize: 13, color: '#6b7280', marginBottom: 2 }}>
              Submitted by <strong>{it.owner}</strong>
              {it.category && <> &middot; {it.category}</>}
              {it.subtype && <> &middot; {it.subtype}</>}
            </div>
            <div style={{ fontSize: 12, color: '#9ca3af' }}>
              {it.createdAt ? new Date(it.createdAt).toLocaleString() : ''}
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, flexShrink: 0 }}>
            {it.kind === 'dept-tool' && (
              <Button size="small" onClick={() => setDeptDetail(it.original as DeptToolApproval)}>
                Details
              </Button>
            )}
            <Button
              type="primary"
              size="small"
              icon={<CheckOutlined />}
              style={{ backgroundColor: '#22C55E', borderColor: '#22C55E' }}
              loading={anyApprovePending}
              onClick={() => approve(it)}
            >
              Approve
            </Button>
            <Button
              danger
              size="small"
              icon={<CloseOutlined />}
              onClick={() => setRejectTarget(it)}
            >
              Reject
            </Button>
          </div>
        </div>

        {(it.kind === 'tool' || it.kind === 'skill') && it.original.definition && (
          <Collapse
            ghost
            size="small"
            style={{ marginTop: 8 }}
            items={[
              {
                key: 'def',
                label: (
                  <span style={{ fontSize: 12, color: '#6b7280' }}>
                    <CodeOutlined /> Definition preview
                  </span>
                ),
                children: (
                  <pre
                    style={{
                      fontSize: 12,
                      background: '#f9fafb',
                      padding: 10,
                      borderRadius: 4,
                      maxHeight: 180,
                      overflow: 'auto',
                      margin: 0,
                    }}
                  >
                    {typeof it.original.definition === 'string'
                      ? it.original.definition
                      : JSON.stringify(it.original.definition, null, 2)}
                  </pre>
                ),
              },
            ]}
          />
        )}
      </div>
    ));
  };

  const historyColumns = [
    {
      title: 'Type',
      key: 'kind',
      width: 110,
      render: (_: any, it: InboxItem) => (
        <Tag color={KIND_COLOR[it.kind]} style={{ margin: 0 }}>
          {KIND_LABEL[it.kind]}
        </Tag>
      ),
    },
    { title: 'Name', dataIndex: 'name', key: 'name' },
    { title: 'Category', dataIndex: 'category', key: 'category' },
    { title: 'Subtype', dataIndex: 'subtype', key: 'subtype' },
    { title: 'Owner', dataIndex: 'owner', key: 'owner', ellipsis: true },
    {
      title: 'Submitted',
      dataIndex: 'createdAt',
      key: 'createdAt',
      width: 170,
      render: (v: string | undefined) => (v ? new Date(v).toLocaleString() : ''),
    },
  ];

  if (isLoading) {
    return (
      <div>
        <PageHeader
          title="Approval Inbox"
          subtitle="Review pending submissions across tools, skills, and dept-authored tools"
        />
        <Spin size="large" style={{ display: 'block', margin: '64px auto' }} />
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="Approval Inbox"
        subtitle="Review pending submissions across tools, skills, and dept-authored tools"
      />

      {/* 3x4 stat grid — rows: status, cols: kind + total */}
      <div
        style={{
          background: '#fff',
          border: '1px solid #f0f0f0',
          borderRadius: 6,
          marginBottom: 12,
          overflow: 'hidden',
        }}
      >
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr>
              <th
                style={{
                  textAlign: 'left',
                  padding: '8px 16px',
                  fontSize: 11,
                  color: '#9ca3af',
                  textTransform: 'uppercase',
                  letterSpacing: '0.05em',
                  fontWeight: 500,
                }}
              >
                Status
              </th>
              <th
                style={{
                  padding: '8px 16px',
                  textAlign: 'right',
                  fontSize: 11,
                  color: '#9ca3af',
                  textTransform: 'uppercase',
                  letterSpacing: '0.05em',
                  fontWeight: 500,
                }}
              >
                Tools
              </th>
              <th
                style={{
                  padding: '8px 16px',
                  textAlign: 'right',
                  fontSize: 11,
                  color: '#9ca3af',
                  textTransform: 'uppercase',
                  letterSpacing: '0.05em',
                  fontWeight: 500,
                }}
              >
                Skills
              </th>
              <th
                style={{
                  padding: '8px 16px',
                  textAlign: 'right',
                  fontSize: 11,
                  color: '#9ca3af',
                  textTransform: 'uppercase',
                  letterSpacing: '0.05em',
                  fontWeight: 500,
                }}
              >
                Dept Tools
              </th>
              <th
                style={{
                  padding: '8px 16px',
                  textAlign: 'right',
                  fontSize: 11,
                  color: '#9ca3af',
                  textTransform: 'uppercase',
                  letterSpacing: '0.05em',
                  fontWeight: 500,
                }}
              >
                Total
              </th>
            </tr>
          </thead>
          <tbody>
            {(['pending', 'approved', 'rejected'] as ItemStatus[]).map((s) => {
              const color = s === 'pending' ? '#F59E0B' : s === 'approved' ? '#22C55E' : '#EF4444';
              return (
                <tr key={s} style={{ borderTop: '1px solid #f0f0f0' }}>
                  <td
                    style={{
                      padding: '10px 16px',
                      fontWeight: 600,
                      textTransform: 'capitalize',
                      color,
                    }}
                  >
                    <span
                      style={{
                        display: 'inline-block',
                        width: 8,
                        height: 8,
                        borderRadius: '50%',
                        background: color,
                        marginRight: 8,
                      }}
                    />
                    {s}
                  </td>
                  <td
                    style={{
                      padding: '10px 16px',
                      textAlign: 'right',
                      fontVariantNumeric: 'tabular-nums',
                    }}
                  >
                    {counts[s].tool}
                  </td>
                  <td
                    style={{
                      padding: '10px 16px',
                      textAlign: 'right',
                      fontVariantNumeric: 'tabular-nums',
                    }}
                  >
                    {counts[s].skill}
                  </td>
                  <td
                    style={{
                      padding: '10px 16px',
                      textAlign: 'right',
                      fontVariantNumeric: 'tabular-nums',
                    }}
                  >
                    {counts[s]['dept-tool']}
                  </td>
                  <td
                    style={{
                      padding: '10px 16px',
                      textAlign: 'right',
                      fontVariantNumeric: 'tabular-nums',
                      fontWeight: 600,
                    }}
                  >
                    {counts[s].all}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Type filter pill */}
      <div style={{ marginBottom: 12 }}>
        <Radio.Group
          optionType="button"
          buttonStyle="solid"
          value={kindFilter}
          onChange={(e) => setKindFilter(e.target.value)}
          options={[
            {
              label: `All (${counts.pending.all + counts.approved.all + counts.rejected.all})`,
              value: 'all',
            },
            {
              label: `Tools (${counts.pending.tool + counts.approved.tool + counts.rejected.tool})`,
              value: 'tool',
            },
            {
              label: `Skills (${counts.pending.skill + counts.approved.skill + counts.rejected.skill})`,
              value: 'skill',
            },
            { label: `Dept Tools (${counts.pending['dept-tool']})`, value: 'dept-tool' },
          ]}
        />
      </div>

      <Tabs
        destroyInactiveTabPane={false}
        items={[
          {
            key: 'pending',
            label: `Pending (${filtered.filter((i) => i.status === 'pending').length})`,
            children: renderPendingCards(filtered.filter((i) => i.status === 'pending')),
          },
          {
            key: 'approved',
            label: `Approved (${filtered.filter((i) => i.status === 'approved').length})`,
            children: (
              <Table
                size="small"
                columns={historyColumns}
                dataSource={filtered.filter((i) => i.status === 'approved')}
                rowKey={(r) => `${r.kind}:${r.id}`}
                pagination={{ pageSize: 20 }}
                style={{ background: '#fff' }}
              />
            ),
          },
          {
            key: 'rejected',
            label: `Rejected (${filtered.filter((i) => i.status === 'rejected').length})`,
            children: (
              <Table
                size="small"
                columns={historyColumns}
                dataSource={filtered.filter((i) => i.status === 'rejected')}
                rowKey={(r) => `${r.kind}:${r.id}`}
                pagination={{ pageSize: 20 }}
                style={{ background: '#fff' }}
              />
            ),
          },
        ]}
      />

      <Modal
        open={!!rejectTarget}
        title={rejectTarget ? `Reject: ${rejectTarget.name}` : ''}
        onCancel={() => {
          setRejectTarget(null);
          setRejectReason('');
        }}
        onOk={submitReject}
        okButtonProps={{ danger: true, disabled: !rejectReason }}
        confirmLoading={rejectTool.isPending || rejectSkill.isPending || rejectDept.isPending}
      >
        <Paragraph>Provide a rejection reason — the submitter will see it.</Paragraph>
        <Input.TextArea
          rows={4}
          value={rejectReason}
          onChange={(e) => setRejectReason(e.target.value)}
          placeholder="Reason for rejection"
        />
      </Modal>

      <Modal
        open={!!deptDetail}
        title={deptDetail ? `Review: ${deptDetail.tool.display_name}` : ''}
        width={720}
        onCancel={() => setDeptDetail(null)}
        footer={[
          <Button key="close" onClick={() => setDeptDetail(null)}>
            Close
          </Button>,
        ]}
      >
        {deptDetail && (
          <>
            <Descriptions column={2} bordered size="small">
              <Descriptions.Item label="Department">{deptDetail.tool.department}</Descriptions.Item>
              <Descriptions.Item label="Tool ID">
                <Text code>{deptDetail.tool.tool_name}</Text>
              </Descriptions.Item>
              <Descriptions.Item label="Impl type">
                {deptDetail.tool.implementation_type}
              </Descriptions.Item>
              <Descriptions.Item label="Lambda ARN">
                {deptDetail.tool.lambda_arn ?? '—'}
              </Descriptions.Item>
              <Descriptions.Item label="Source S3 key" span={2}>
                {deptDetail.tool.lambda_source_s3_key ?? '—'}
              </Descriptions.Item>
              <Descriptions.Item label="Description" span={2}>
                {deptDetail.tool.description}
              </Descriptions.Item>
              <Descriptions.Item label="Requested by">{deptDetail.requested_by}</Descriptions.Item>
              <Descriptions.Item label="Reason">{deptDetail.reason ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="Notes" span={2}>
                {deptDetail.submission_notes ?? '—'}
              </Descriptions.Item>
            </Descriptions>
            <div style={{ marginTop: 12 }}>
              <Text strong>Input schema</Text>
              <pre style={{ background: '#f5f5f5', padding: 8, fontSize: 12 }}>
                {JSON.stringify(deptDetail.tool.input_schema, null, 2)}
              </pre>
              <Text strong>Output schema</Text>
              <pre style={{ background: '#f5f5f5', padding: 8, fontSize: 12 }}>
                {JSON.stringify(deptDetail.tool.output_schema, null, 2)}
              </pre>
            </div>
          </>
        )}
      </Modal>
    </div>
  );
}

export default ApprovalInboxPage;
