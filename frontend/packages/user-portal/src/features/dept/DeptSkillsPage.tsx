import React, { useState } from 'react';
import { Table, Button, Tabs, Collapse, Input, Space, message, Spin } from 'antd';
import { CheckOutlined, CloseOutlined, CodeOutlined, PlusOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { apiClient } from '@a2tw/api-client';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import SkillAuthorModal from '../skills/SkillAuthorModal';

/* ---- styles ---- */
const statBoxStyle: React.CSSProperties = {
  flex: 1,
  padding: '10px 20px',
  borderRight: '1px solid #f0f0f0',
  textAlign: 'center' as const,
};

const counterLabel: React.CSSProperties = {
  fontSize: 11,
  color: '#9ca3af',
  textTransform: 'uppercase' as const,
  letterSpacing: '0.05em',
};

const reviewCardStyle: React.CSSProperties = {
  background: '#fff',
  border: '1px solid #f0f0f0',
  borderRadius: 6,
  padding: 16,
  marginBottom: 10,
};

/* ---- component ---- */
function DeptSkillsPage() {
  const [rejectReasons, setRejectReasons] = useState<Record<string, string>>({});
  const [authorOpen, setAuthorOpen] = useState(false);
  const queryClient = useQueryClient();

  /* fetch skills scoped to this department */
  const { data, isLoading } = useQuery({
    queryKey: ['dept', 'skills'],
    queryFn: () =>
      apiClient
        .get<{ items: any[]; total: number }>('/api/v1/skills', {
          params: { scope: 'department' },
        })
        .then((r) => r.data),
  });

  const approveMutation = useMutation({
    mutationFn: (id: string) =>
      apiClient.post(`/api/v1/skills/${id}/approve`, { comment: 'Approved by dept admin' }).then((r) => r.data),
    onSuccess: () => {
      message.success('Skill approved');
      queryClient.invalidateQueries({ queryKey: ['dept', 'skills'] });
    },
    onError: () => message.error('Failed to approve skill'),
  });

  const rejectMutation = useMutation({
    mutationFn: ({ id, comment }: { id: string; comment: string }) =>
      apiClient.post(`/api/v1/skills/${id}/reject`, { action: 'reject', comment }).then((r) => r.data),
    onSuccess: () => {
      message.success('Skill rejected');
      setRejectReasons({});
      queryClient.invalidateQueries({ queryKey: ['dept', 'skills'] });
    },
    onError: () => message.error('Failed to reject skill'),
  });

  const allSkills: any[] = data?.items ?? [];
  const pendingSkills = allSkills.filter((s) => s.status === 'pending_approval');
  const approvedSkills = allSkills.filter((s) => s.status === 'approved' || s.status === 'active');
  const rejectedSkills = allSkills.filter((s) => s.status === 'rejected');

  /* table columns for approved / all views */
  const tableColumns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
    { title: 'Category', dataIndex: 'category', key: 'category' },
    { title: 'Type', dataIndex: 'skill_type', key: 'skill_type' },
    { title: 'Submitted By', dataIndex: 'owner_id', key: 'owner_id', ellipsis: true },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 120,
      render: (status: string) => {
        const color =
          status === 'approved' || status === 'active'
            ? '#22C55E'
            : status === 'rejected'
              ? '#EF4444'
              : '#F59E0B';
        return (
          <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <span
              style={{
                width: 8,
                height: 8,
                borderRadius: '50%',
                background: color,
                display: 'inline-block',
              }}
            />
            {status}
          </span>
        );
      },
    },
    {
      title: 'Submitted',
      dataIndex: 'created_at',
      key: 'created_at',
      width: 120,
      render: (v: string) => (v ? new Date(v).toLocaleDateString() : '-'),
    },
  ];

  /* pending review cards */
  const renderReviewCards = () => {
    if (pendingSkills.length === 0) {
      return (
        <div style={{ padding: 40, textAlign: 'center', color: '#9ca3af' }}>
          No skills pending review from department members.
        </div>
      );
    }

    return pendingSkills.map((skill: any) => (
      <div key={skill.id} style={reviewCardStyle}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <div>
            <div style={{ fontWeight: 600, fontSize: 15, marginBottom: 4 }}>{skill.name}</div>
            <div style={{ fontSize: 13, color: '#6b7280', marginBottom: 2 }}>
              Submitted by <strong>{skill.owner_id}</strong>
              {skill.category && <> &middot; {skill.category}</>}
              {skill.skill_type && <> &middot; {skill.skill_type}</>}
            </div>
            <div style={{ fontSize: 12, color: '#9ca3af' }}>
              {skill.created_at ? new Date(skill.created_at).toLocaleString() : ''}
            </div>
          </div>

          <div style={{ display: 'flex', gap: 8, flexShrink: 0 }}>
            <Button
              type="primary"
              size="small"
              icon={<CheckOutlined />}
              style={{ backgroundColor: '#22C55E', borderColor: '#22C55E' }}
              loading={approveMutation.isPending}
              onClick={() => approveMutation.mutate(skill.id)}
            >
              Approve
            </Button>
            <Button
              danger
              size="small"
              icon={<CloseOutlined />}
              loading={rejectMutation.isPending}
              onClick={() =>
                rejectMutation.mutate({
                  id: skill.id,
                  comment: rejectReasons[skill.id] || 'Rejected by dept admin',
                })
              }
            >
              Reject
            </Button>
          </div>
        </div>

        {/* reject reason input */}
        <div style={{ marginTop: 8 }}>
          <Input
            size="small"
            placeholder="Optional rejection reason..."
            value={rejectReasons[skill.id] ?? ''}
            onChange={(e) =>
              setRejectReasons((prev) => ({ ...prev, [skill.id]: e.target.value }))
            }
            style={{ maxWidth: 400 }}
          />
        </div>

        {/* collapsible definition preview */}
        {skill.definition && (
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
                    {typeof skill.definition === 'string'
                      ? skill.definition
                      : JSON.stringify(skill.definition, null, 2)}
                  </pre>
                ),
              },
            ]}
          />
        )}
      </div>
    ));
  };

  if (isLoading) {
    return (
      <div>
        <PageHeader title="Department Skills" subtitle="Review skill submissions from department members" />
        <Spin size="large" style={{ display: 'block', margin: '64px auto' }} />
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="Department Skills"
        subtitle="Author SKILL.md-based skills and review department submissions"
        extra={
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => setAuthorOpen(true)}
          >
            Author new skill
          </Button>
        }
      />

      <SkillAuthorModal
        open={authorOpen}
        onClose={() => setAuthorOpen(false)}
      />

      {/* ---- compact stat counters ---- */}
      <div
        style={{
          display: 'flex',
          background: '#fff',
          border: '1px solid #f0f0f0',
          borderRadius: 6,
          marginBottom: 16,
        }}
      >
        <div style={statBoxStyle}>
          <div style={counterLabel}>Pending</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#F59E0B' }}>{pendingSkills.length}</div>
        </div>
        <div style={statBoxStyle}>
          <div style={counterLabel}>Approved</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#22C55E' }}>{approvedSkills.length}</div>
        </div>
        <div style={{ ...statBoxStyle, borderRight: 'none' }}>
          <div style={counterLabel}>Rejected</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#EF4444' }}>{rejectedSkills.length}</div>
        </div>
      </div>

      {/* ---- tabs ---- */}
      <Tabs
        items={[
          {
            key: 'pending',
            label: `Pending Review (${pendingSkills.length})`,
            children: renderReviewCards(),
          },
          {
            key: 'approved',
            label: `Approved (${approvedSkills.length})`,
            children: (
              <Table
                size="small"
                columns={tableColumns}
                dataSource={approvedSkills}
                rowKey="id"
                pagination={{ pageSize: 20 }}
                style={{ background: '#fff' }}
              />
            ),
          },
          {
            key: 'rejected',
            label: `Rejected (${rejectedSkills.length})`,
            children: (
              <Table
                size="small"
                columns={tableColumns}
                dataSource={rejectedSkills}
                rowKey="id"
                pagination={{ pageSize: 20 }}
                style={{ background: '#fff' }}
              />
            ),
          },
          {
            key: 'all',
            label: `All (${allSkills.length})`,
            children: (
              <Table
                size="small"
                columns={tableColumns}
                dataSource={allSkills}
                rowKey="id"
                pagination={{ pageSize: 20 }}
                style={{ background: '#fff' }}
              />
            ),
          },
        ]}
      />
    </div>
  );
}

export default DeptSkillsPage;
