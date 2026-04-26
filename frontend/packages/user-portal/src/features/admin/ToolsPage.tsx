import React, { useState } from 'react';
import { Table, Button, Tabs, Collapse, message, Spin } from 'antd';
import { CheckOutlined, CloseOutlined, CodeOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { useTools, useToolMarketplace, apiClient } from '@a2tw/api-client';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { DeptToolApprovalsTable, useDeptToolApprovalsCount } from './DeptToolApprovalsPage';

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

function ToolsPage() {
  // Use marketplace endpoint for admin view — returns all org-wide tools, not just current user's
  const { data: ownData, isLoading: ownLoading } = useTools({ limit: 200 });
  const { data: marketData, isLoading: marketLoading } = useToolMarketplace({ limit: 200 });
  const isLoading = ownLoading || marketLoading;
  const queryClient = useQueryClient();
  const [rejectReason, setRejectReason] = useState('');
  const deptPendingCount = useDeptToolApprovalsCount();

  // Merge user-owned tools (includes draft/pending) with marketplace (approved/published)
  const ownTools = ownData?.items ?? [];
  const marketTools = marketData?.items ?? [];
  const seenIds = new Set<string>();
  const allTools: any[] = [];
  for (const t of [...ownTools, ...marketTools]) {
    if (!seenIds.has(t.id)) {
      seenIds.add(t.id);
      allTools.push(t);
    }
  }
  const pendingTools = allTools.filter((t) => t.status === 'pending_approval');
  const approvedTools = allTools.filter((t) => t.status === 'approved' || t.status === 'active');
  const rejectedTools = allTools.filter((t) => t.status === 'rejected');

  const approveMutation = useMutation({
    mutationFn: (id: string) =>
      apiClient.post(`/api/v1/tools/${id}/approve`, { comment: 'Approved' }).then((r) => r.data),
    onSuccess: () => {
      message.success('Tool approved');
      queryClient.invalidateQueries({ queryKey: ['tools'] });
    },
    onError: () => message.error('Failed to approve tool'),
  });

  const rejectMutation = useMutation({
    mutationFn: ({ id, comment }: { id: string; comment: string }) =>
      apiClient.post(`/api/v1/tools/${id}/reject`, { action: 'reject', comment }).then((r) => r.data),
    onSuccess: () => {
      message.success('Tool rejected');
      setRejectReason('');
      queryClient.invalidateQueries({ queryKey: ['tools'] });
    },
    onError: () => message.error('Failed to reject tool'),
  });

  /* approved / all table columns */
  const tableColumns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
    { title: 'Category', dataIndex: 'category', key: 'category' },
    { title: 'Type', dataIndex: 'tool_type', key: 'tool_type' },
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
    if (pendingTools.length === 0) {
      return (
        <div style={{ padding: 40, textAlign: 'center', color: '#9ca3af' }}>
          No tools pending review.
        </div>
      );
    }
    return pendingTools.map((tool: any) => (
      <div key={tool.id} style={reviewCardStyle}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <div>
            <div style={{ fontWeight: 600, fontSize: 15, marginBottom: 4 }}>{tool.name}</div>
            <div style={{ fontSize: 13, color: '#6b7280', marginBottom: 2 }}>
              Submitted by <strong>{tool.owner_id}</strong>
              {tool.category && <> &middot; {tool.category}</>}
              {tool.tool_type && <> &middot; {tool.tool_type}</>}
            </div>
            <div style={{ fontSize: 12, color: '#9ca3af' }}>
              {tool.created_at ? new Date(tool.created_at).toLocaleString() : ''}
            </div>
          </div>

          <div style={{ display: 'flex', gap: 8, flexShrink: 0 }}>
            <Button
              type="primary"
              size="small"
              icon={<CheckOutlined />}
              style={{ backgroundColor: '#22C55E', borderColor: '#22C55E' }}
              loading={approveMutation.isPending}
              onClick={() => approveMutation.mutate(tool.id)}
            >
              Approve
            </Button>
            <Button
              danger
              size="small"
              icon={<CloseOutlined />}
              loading={rejectMutation.isPending}
              onClick={() => rejectMutation.mutate({ id: tool.id, comment: rejectReason || 'Rejected' })}
            >
              Reject
            </Button>
          </div>
        </div>

        {/* collapsible definition preview */}
        {tool.definition && (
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
                    {typeof tool.definition === 'string'
                      ? tool.definition
                      : JSON.stringify(tool.definition, null, 2)}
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
        <PageHeader title="Tool Management" subtitle="Review and manage tool submissions" />
        <Spin size="large" style={{ display: 'block', margin: '64px auto' }} />
      </div>
    );
  }

  return (
    <div>
      <PageHeader title="Tool Management" subtitle="Review and manage tool submissions" />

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
          <div style={{ fontSize: 24, fontWeight: 700, color: '#F59E0B' }}>{pendingTools.length}</div>
        </div>
        <div style={statBoxStyle}>
          <div style={counterLabel}>Approved</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#22C55E' }}>{approvedTools.length}</div>
        </div>
        <div style={statBoxStyle}>
          <div style={counterLabel}>Rejected</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#EF4444' }}>{rejectedTools.length}</div>
        </div>
        <div style={{ ...statBoxStyle, borderRight: 'none' }}>
          <div style={counterLabel}>Dept Requests</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#3B82F6' }}>{deptPendingCount}</div>
        </div>
      </div>

      {/* ---- tabs ---- */}
      <Tabs
        destroyInactiveTabPane={false}
        items={[
          {
            key: 'pending',
            label: `Pending Review (${pendingTools.length})`,
            children: renderReviewCards(),
          },
          {
            key: 'approved',
            label: `Approved (${approvedTools.length})`,
            children: (
              <Table
                size="small"
                columns={tableColumns}
                dataSource={approvedTools}
                rowKey="id"
                pagination={{ pageSize: 20 }}
                style={{ background: '#fff' }}
              />
            ),
          },
          {
            key: 'all',
            label: `All Tools (${allTools.length})`,
            children: (
              <Table
                size="small"
                columns={tableColumns}
                dataSource={allTools}
                rowKey="id"
                pagination={{ pageSize: 20 }}
                style={{ background: '#fff' }}
              />
            ),
          },
          {
            key: 'dept-requests',
            label: `Dept-Authored Tools (${deptPendingCount})`,
            children: <DeptToolApprovalsTable />,
          },
        ]}
      />
    </div>
  );
}

export default ToolsPage;
