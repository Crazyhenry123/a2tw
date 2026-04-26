import React, { useState } from 'react';
import { Table, Button, Tabs, Collapse, message, Spin } from 'antd';
import { CheckOutlined, CloseOutlined, CodeOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { useSkills, useSkillMarketplace, apiClient } from '@a2tw/api-client';
import { useMutation, useQueryClient } from '@tanstack/react-query';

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

function SkillsPage() {
  // Use marketplace endpoint for admin view — returns all org-wide skills, not just current user's
  const { data: ownData, isLoading: ownLoading } = useSkills();
  const { data: marketData, isLoading: marketLoading } = useSkillMarketplace();
  const isLoading = ownLoading || marketLoading;
  const queryClient = useQueryClient();
  const [rejectReason, setRejectReason] = useState('');

  // Merge user-owned skills (includes draft/pending) with marketplace (approved/published)
  const ownSkills = ownData?.items ?? [];
  const marketSkills = marketData?.items ?? [];
  const seenIds = new Set<string>();
  const allSkills: any[] = [];
  for (const s of [...ownSkills, ...marketSkills]) {
    if (!seenIds.has(s.id)) {
      seenIds.add(s.id);
      allSkills.push(s);
    }
  }
  const pendingSkills = allSkills.filter((s) => s.status === 'pending_approval');
  const approvedSkills = allSkills.filter((s) => s.status === 'approved' || s.status === 'active');
  const rejectedSkills = allSkills.filter((s) => s.status === 'rejected');

  const approveMutation = useMutation({
    mutationFn: (id: string) =>
      apiClient.post(`/api/v1/skills/${id}/approve`, { comment: 'Approved' }).then((r) => r.data),
    onSuccess: () => {
      message.success('Skill approved');
      queryClient.invalidateQueries({ queryKey: ['skills'] });
    },
    onError: () => message.error('Failed to approve skill'),
  });

  const rejectMutation = useMutation({
    mutationFn: ({ id, comment }: { id: string; comment: string }) =>
      apiClient.post(`/api/v1/skills/${id}/reject`, { action: 'reject', comment }).then((r) => r.data),
    onSuccess: () => {
      message.success('Skill rejected');
      setRejectReason('');
      queryClient.invalidateQueries({ queryKey: ['skills'] });
    },
    onError: () => message.error('Failed to reject skill'),
  });

  /* approved / all table columns */
  const tableColumns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
    { title: 'Category', dataIndex: 'category', key: 'category' },
    { title: 'Type', dataIndex: 'skill_type', key: 'skill_type' },
    { title: 'Owner', dataIndex: 'owner_id', key: 'owner_id', ellipsis: true },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 120,
      render: (status: string) => {
        const color = status === 'approved' || status === 'active' ? '#22C55E' : status === 'rejected' ? '#EF4444' : '#F59E0B';
        return (
          <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <span style={{ width: 8, height: 8, borderRadius: '50%', background: color, display: 'inline-block' }} />
            {status}
          </span>
        );
      },
    },
  ];

  const renderReviewCards = () => {
    if (pendingSkills.length === 0) {
      return (
        <div style={{ padding: 40, textAlign: 'center', color: '#9ca3af' }}>
          No skills pending review.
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
              onClick={() => rejectMutation.mutate({ id: skill.id, comment: rejectReason || 'Rejected' })}
            >
              Reject
            </Button>
          </div>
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
        <PageHeader title="Skill Management" subtitle="Review and manage skill submissions" />
        <Spin size="large" style={{ display: 'block', margin: '64px auto' }} />
      </div>
    );
  }

  return (
    <div>
      <PageHeader title="Skill Management" subtitle="Review and manage skill submissions" />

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
            key: 'all',
            label: `All Skills (${allSkills.length})`,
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

export default SkillsPage;
