import React, { useState } from 'react';
import { Table, Button, Tag, Modal, Input, message, Space, Descriptions, Typography } from 'antd';
import { PageHeader } from '@a2tw/design-system';
import { apiClient } from '@a2tw/api-client';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';

const { Text, Paragraph } = Typography;

interface ApprovalRequest {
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

export function useDeptToolApprovalsCount() {
  const q = useQuery<ApprovalRequest[]>({
    queryKey: ['admin', 'dept-tool-approvals', 'pending'],
    queryFn: () =>
      apiClient
        .get<ApprovalRequest[]>('/api/v1/admin/dept-tool-approvals', { params: { status: 'pending' } })
        .then((r) => r.data),
  });
  return q.data?.length ?? 0;
}

export function DeptToolApprovalsTable() {
  const qc = useQueryClient();
  const [active, setActive] = useState<ApprovalRequest | null>(null);
  const [rejecting, setRejecting] = useState<ApprovalRequest | null>(null);
  const [rejectComment, setRejectComment] = useState('');

  const q = useQuery<ApprovalRequest[]>({
    queryKey: ['admin', 'dept-tool-approvals', 'pending'],
    queryFn: () =>
      apiClient
        .get<ApprovalRequest[]>('/api/v1/admin/dept-tool-approvals', { params: { status: 'pending' } })
        .then((r) => r.data),
  });

  const approveMut = useMutation({
    mutationFn: (id: string) =>
      apiClient.post(`/api/v1/admin/dept-tool-approvals/${id}/approve`, {}).then((r) => r.data),
    onSuccess: () => {
      message.success('Approved');
      setActive(null);
      qc.invalidateQueries({ queryKey: ['admin', 'dept-tool-approvals'] });
      qc.invalidateQueries({ queryKey: ['dept-tools'] });
    },
  });

  const rejectMut = useMutation({
    mutationFn: ({ id, comment }: { id: string; comment: string }) =>
      apiClient.post(`/api/v1/admin/dept-tool-approvals/${id}/reject`, { comment }).then((r) => r.data),
    onSuccess: () => {
      message.success('Rejected');
      setRejecting(null);
      setRejectComment('');
      setActive(null);
      qc.invalidateQueries({ queryKey: ['admin', 'dept-tool-approvals'] });
      qc.invalidateQueries({ queryKey: ['dept-tools'] });
    },
  });

  return (
    <>
      <Table
        rowKey="request_id"
        loading={q.isLoading}
        dataSource={q.data ?? []}
        columns={[
          { title: 'Department', dataIndex: ['tool', 'department'], width: 160 },
          { title: 'Tool', render: (_: any, r: ApprovalRequest) => <Text strong>{r.tool.display_name}</Text> },
          { title: 'ID', dataIndex: ['tool', 'tool_name'], render: (v) => <Text code>{v}</Text> },
          { title: 'Impl', dataIndex: ['tool', 'implementation_type'] },
          { title: 'Reason', dataIndex: 'reason' },
          { title: 'Submitted', dataIndex: 'created_at', render: (v) => v?.slice(0, 19) },
          {
            title: 'Action',
            render: (_: any, r: ApprovalRequest) => <Button size="small" onClick={() => setActive(r)}>Review</Button>,
          },
        ]}
      />

      <Modal
        open={!!active}
        title={active ? `Review: ${active.tool.display_name}` : ''}
        width={720}
        onCancel={() => setActive(null)}
        footer={[
          <Button key="close" onClick={() => setActive(null)}>Close</Button>,
          <Button key="reject" danger onClick={() => { if (active) setRejecting(active); }}>Reject</Button>,
          <Button key="approve" type="primary" loading={approveMut.isPending} onClick={() => active && approveMut.mutate(active.request_id)}>
            Approve
          </Button>,
        ]}
      >
        {active && (
          <>
            <Descriptions column={2} bordered size="small">
              <Descriptions.Item label="Department">{active.tool.department}</Descriptions.Item>
              <Descriptions.Item label="Tool ID"><Text code>{active.tool.tool_name}</Text></Descriptions.Item>
              <Descriptions.Item label="Impl type">{active.tool.implementation_type}</Descriptions.Item>
              <Descriptions.Item label="Lambda ARN">{active.tool.lambda_arn ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="Source S3 key" span={2}>{active.tool.lambda_source_s3_key ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="Description" span={2}>{active.tool.description}</Descriptions.Item>
              <Descriptions.Item label="Requested by">{active.requested_by}</Descriptions.Item>
              <Descriptions.Item label="Reason">{active.reason ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="Notes" span={2}>{active.submission_notes ?? '—'}</Descriptions.Item>
            </Descriptions>
            <div style={{ marginTop: 12 }}>
              <Text strong>Input schema</Text>
              <pre style={{ background: '#f5f5f5', padding: 8, fontSize: 12 }}>{JSON.stringify(active.tool.input_schema, null, 2)}</pre>
              <Text strong>Output schema</Text>
              <pre style={{ background: '#f5f5f5', padding: 8, fontSize: 12 }}>{JSON.stringify(active.tool.output_schema, null, 2)}</pre>
            </div>
          </>
        )}
      </Modal>

      <Modal
        open={!!rejecting}
        title="Reject submission"
        onCancel={() => setRejecting(null)}
        onOk={() => rejecting && rejectComment && rejectMut.mutate({ id: rejecting.request_id, comment: rejectComment })}
        okButtonProps={{ danger: true, disabled: !rejectComment }}
        confirmLoading={rejectMut.isPending}
      >
        <Paragraph>Provide a rejection reason — the dept admin will see it and can resubmit after fixes.</Paragraph>
        <Input.TextArea rows={4} value={rejectComment} onChange={(e) => setRejectComment(e.target.value)} />
      </Modal>
    </>
  );
}

function DeptToolApprovalsPage() {
  return (
    <div>
      <PageHeader title="Dept tool approvals" subtitle="Review tools authored by department admins before they go live" />
      <DeptToolApprovalsTable />
    </div>
  );
}

export default DeptToolApprovalsPage;
