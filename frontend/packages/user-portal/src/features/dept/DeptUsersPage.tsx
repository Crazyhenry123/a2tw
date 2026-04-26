import React, { useState } from 'react';
import { Button, Form, InputNumber, Tag, message, Spin, Input, Card, Space, Divider } from 'antd';
import { SaveOutlined, UserOutlined, SearchOutlined, DownOutlined, RightOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { apiClient } from '@a2tw/api-client';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';

/* ---- types ---- */
interface DeptUser {
  id: string;
  display_name: string;
  email: string;
  department: string;
  job_title: string;
  role: string;
  role_name: string;
  status: string;
  quota_usage: {
    workspaces: number;
    agents: number;
    mobs: number;
    deployed_systems: number;
    tokens_used: number;
  };
  quota_overrides: {
    max_workspaces?: number;
    max_agents?: number;
    max_mobs?: number;
    max_deployed_systems?: number;
    monthly_token_limit?: number;
  } | null;
}

interface QuotaOverrideForm {
  max_workspaces: number;
  max_agents: number;
  max_mobs: number;
  max_deployed_systems: number;
  monthly_token_limit: number;
}

const statusColor = (s: string) =>
  s === 'active' ? 'green' : s === 'suspended' ? 'red' : 'default';

function DeptUsersPage() {
  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const queryClient = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ['dept', 'users'],
    queryFn: () =>
      apiClient.get<{ items: DeptUser[]; total: number }>('/api/v1/dept/users').then((r) => r.data),
  });

  const updateQuotaMutation = useMutation({
    mutationFn: ({ userId, values }: { userId: string; values: QuotaOverrideForm }) =>
      apiClient.put(`/api/v1/dept/users/${userId}/quotas`, values).then((r) => r.data),
    onSuccess: () => {
      message.success('Quota overrides saved');
      queryClient.invalidateQueries({ queryKey: ['dept', 'users'] });
    },
    onError: () => message.error('Failed to update quotas'),
  });

  const allUsers: DeptUser[] = data?.items ?? [];
  const users = search
    ? allUsers.filter(
        (u) =>
          u.display_name?.toLowerCase().includes(search.toLowerCase()) ||
          u.email?.toLowerCase().includes(search.toLowerCase()),
      )
    : allUsers;

  const selectedUser = users.find((u) => u.id === selectedUserId) ?? null;

  if (isLoading) {
    return (
      <div>
        <PageHeader title="Department Users" subtitle="Manage users and quota overrides" />
        <Spin size="large" style={{ display: 'block', margin: '64px auto' }} />
      </div>
    );
  }

  return (
    <div>
      <PageHeader title="Department Users" subtitle="Manage users and quota overrides" />

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 400px', gap: 16, alignItems: 'start' }}>
        {/* ---- left: user list ---- */}
        <Card size="small" title={`Users (${users.length})`}
          extra={
            <Input placeholder="Search…" prefix={<SearchOutlined style={{ color: '#9ca3af' }} />}
              value={search} onChange={(e) => setSearch(e.target.value)} allowClear
              style={{ width: 200 }} size="small" />
          }
        >
          <div style={{ maxHeight: 600, overflowY: 'auto' }}>
            {users.map((u) => {
              const isSelected = selectedUserId === u.id;
              const qu = u.quota_usage;
              return (
                <div
                  key={u.id}
                  onClick={() => setSelectedUserId(isSelected ? null : u.id)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') setSelectedUserId(isSelected ? null : u.id); }}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 10,
                    padding: '10px 12px', cursor: 'pointer', borderRadius: 6,
                    background: isSelected ? '#EEF2FF' : 'transparent',
                    border: isSelected ? '1px solid #818CF8' : '1px solid transparent',
                    marginBottom: 4, transition: 'all 0.15s',
                  }}
                >
                  <span style={{ color: '#9ca3af', fontSize: 12, width: 16, flexShrink: 0 }}>
                    {isSelected ? <DownOutlined /> : <RightOutlined />}
                  </span>
                  <span style={{
                    width: 28, height: 28, borderRadius: '50%', background: '#e5e7eb',
                    display: 'inline-flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0,
                  }}>
                    <UserOutlined style={{ color: '#6b7280', fontSize: 12 }} />
                  </span>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontWeight: 500, fontSize: 13 }}>{u.display_name || u.email}</div>
                    <div style={{ fontSize: 11, color: '#9ca3af', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {u.email}
                    </div>
                  </div>
                  <Tag color={statusColor(u.status)} style={{ margin: 0 }}>{u.status}</Tag>
                  <div style={{ textAlign: 'right', fontSize: 11, color: '#6b7280', lineHeight: 1.4, flexShrink: 0 }}>
                    <div>WS: {qu?.workspaces ?? 0}/{u.quota_overrides?.max_workspaces ?? '∞'} · Agents: {qu?.agents ?? 0}/{u.quota_overrides?.max_agents ?? '∞'}</div>
                    <div>Tokens: {(qu?.tokens_used ?? 0).toLocaleString()}/{u.quota_overrides?.monthly_token_limit ? (u.quota_overrides.monthly_token_limit / 1e6).toFixed(0) + 'M' : '∞'}</div>
                  </div>
                </div>
              );
            })}
            {users.length === 0 && (
              <div style={{ padding: 32, textAlign: 'center', color: '#9ca3af' }}>No users found</div>
            )}
          </div>
        </Card>

        {/* ---- right: detail / quota panel ---- */}
        <Card size="small" title={selectedUser ? `Quota Overrides` : 'Select a user'}
          style={{ position: 'sticky', top: 80 }}
        >
          {!selectedUser ? (
            <div style={{ padding: 32, textAlign: 'center', color: '#9ca3af' }}>
              Click a user on the left to view usage and set quota overrides.
            </div>
          ) : (
            <div>
              <div style={{ marginBottom: 16 }}>
                <div style={{ fontWeight: 600, fontSize: 14 }}>{selectedUser.display_name || selectedUser.email}</div>
                <div style={{ fontSize: 12, color: '#6b7280' }}>{selectedUser.email}</div>
                <div style={{ fontSize: 12, color: '#6b7280' }}>Role: {selectedUser.role_name}</div>
                {selectedUser.job_title && <div style={{ fontSize: 12, color: '#6b7280' }}>Title: {selectedUser.job_title}</div>}
                <div style={{ fontSize: 12, color: '#6b7280' }}>Department: {selectedUser.department}</div>
              </div>

              <Divider style={{ margin: '12px 0' }}>Current Usage</Divider>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px 16px', marginBottom: 16 }}>
                {(() => {
                  const qu = selectedUser.quota_usage;
                  const qo = selectedUser.quota_overrides;
                  const fmt = (used: number, limit?: number | null) =>
                    limit != null ? `${used} / ${limit}` : `${used}`;
                  const items: [string, string][] = [
                    ['Workspaces', fmt(qu?.workspaces ?? 0, qo?.max_workspaces)],
                    ['Agents', fmt(qu?.agents ?? 0, qo?.max_agents)],
                    ['MOBs', fmt(qu?.mobs ?? 0, qo?.max_mobs)],
                    ['Deployed', fmt(qu?.deployed_systems ?? 0, qo?.max_deployed_systems)],
                    ['Tokens', fmt(qu?.tokens_used ?? 0, qo?.monthly_token_limit)],
                  ];
                  return items.map(([label, val]) => (
                    <div key={label} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12 }}>
                      <span style={{ color: '#6b7280' }}>{label}</span>
                      <span style={{ fontFamily: 'monospace', fontWeight: 500 }}>{val}</span>
                    </div>
                  ));
                })()}
              </div>

              <Divider style={{ margin: '12px 0' }}>Set Overrides</Divider>
              <QuotaFormPanel
                key={selectedUser.id}
                user={selectedUser}
                onSave={(userId, values) => updateQuotaMutation.mutate({ userId, values })}
                saving={updateQuotaMutation.isPending}
              />
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

/* ---- quota form in the right panel ---- */
const QuotaFormPanel: React.FC<{
  user: DeptUser;
  onSave: (userId: string, values: QuotaOverrideForm) => void;
  saving: boolean;
}> = ({ user, onSave, saving }) => {
  const [form] = Form.useForm<QuotaOverrideForm>();
  const o = user.quota_overrides;

  return (
    <Form<QuotaOverrideForm>
      form={form}
      layout="vertical"
      size="small"
      initialValues={{
        max_workspaces: o?.max_workspaces ?? 0,
        max_agents: o?.max_agents ?? 0,
        max_mobs: o?.max_mobs ?? 0,
        max_deployed_systems: o?.max_deployed_systems ?? 0,
        monthly_token_limit: o?.monthly_token_limit ?? 0,
      }}
      onFinish={(v) => onSave(user.id, v)}
    >
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0 12px' }}>
        <Form.Item name="max_workspaces" label="Max Workspaces">
          <InputNumber min={0} style={{ width: '100%' }} />
        </Form.Item>
        <Form.Item name="max_agents" label="Max Agents">
          <InputNumber min={0} style={{ width: '100%' }} />
        </Form.Item>
        <Form.Item name="max_mobs" label="Max MOBs">
          <InputNumber min={0} style={{ width: '100%' }} />
        </Form.Item>
        <Form.Item name="max_deployed_systems" label="Max Deployed">
          <InputNumber min={0} style={{ width: '100%' }} />
        </Form.Item>
      </div>
      <Form.Item name="monthly_token_limit" label="Monthly Token Limit">
        <InputNumber min={0} style={{ width: '100%' }} />
      </Form.Item>
      <Button type="primary" icon={<SaveOutlined />} htmlType="submit" loading={saving} block>
        Save Overrides
      </Button>
    </Form>
  );
};

export default DeptUsersPage;
