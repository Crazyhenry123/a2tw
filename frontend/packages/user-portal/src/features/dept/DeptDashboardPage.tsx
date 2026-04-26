import React from 'react';
import { Spin, Empty, Table, Progress } from 'antd';
import { PageHeader } from '@a2tw/design-system';
import { apiClient } from '@a2tw/api-client';
import { useQuery } from '@tanstack/react-query';

/* ---- styles ---- */
const statsRowStyle: React.CSSProperties = {
  display: 'flex',
  background: '#fff',
  border: '1px solid #f0f0f0',
  borderRadius: 6,
  marginBottom: 16,
};

const statCellStyle: React.CSSProperties = {
  flex: 1,
  padding: '12px 20px',
  borderRight: '1px solid #f0f0f0',
  textAlign: 'center' as const,
};

const counterLabel: React.CSSProperties = {
  fontSize: 11,
  color: '#9ca3af',
  textTransform: 'uppercase' as const,
  letterSpacing: '0.05em',
};

const panelStyle: React.CSSProperties = {
  background: '#fff',
  border: '1px solid #f0f0f0',
  borderRadius: 6,
  padding: 16,
};

const panelTitleStyle: React.CSSProperties = {
  fontSize: 13,
  fontWeight: 600,
  color: '#6b7280',
  textTransform: 'uppercase' as const,
  letterSpacing: '0.04em',
  marginBottom: 12,
};

/* ---- types ---- */
interface DeptDashboardData {
  user_count: number;
  total_agents: number;
  total_mobs: number;
  active_systems: number;
  top_users: Array<{
    user_id: string;
    display_name: string;
    email: string;
    usage_count: number;
  }>;
  throttles: {
    max_agents: number;
    max_mobs: number;
    max_workspaces: number;
    max_deployed_systems: number;
    monthly_token_limit: number;
    max_knowledge_bases: number;
  };
}

/* ---- component ---- */
function DeptDashboardPage() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ['dept', 'dashboard'],
    queryFn: async () => {
      const r = await apiClient.get<DeptDashboardData>('/api/v1/dept/dashboard');
      return r.data;
    },
    retry: 1,
  });

  if (isLoading) {
    return (
      <div>
        <PageHeader title="Department Dashboard" subtitle="Overview of your department" />
        <Spin size="large" style={{ display: 'block', margin: '64px auto' }} />
      </div>
    );
  }

  if (!data) {
    return (
      <div>
        <PageHeader title="Department Dashboard" subtitle="Overview of your department" />
        <Empty description={isError ? "Failed to load dashboard data" : "No dashboard data available"} style={{ marginTop: 64 }} />
      </div>
    );
  }

  const topUsersColumns = [
    { title: 'User', dataIndex: 'display_name', key: 'display_name' },
    { title: 'Email', dataIndex: 'email', key: 'email', ellipsis: true },
    {
      title: 'Usage',
      dataIndex: 'usage_count',
      key: 'usage_count',
      width: 100,
      align: 'right' as const,
      render: (v: number) => v?.toLocaleString() ?? 0,
    },
  ];

  const throttles = data.throttles;

  const throttleItems = throttles
    ? [
        { label: 'Max Agents', value: throttles.max_agents },
        { label: 'Max MOBs', value: throttles.max_mobs },
        { label: 'Max Workspaces', value: throttles.max_workspaces },
        { label: 'Max Deployed Systems', value: throttles.max_deployed_systems },
        { label: 'Monthly Token Limit', value: throttles.monthly_token_limit },
        { label: 'Max Knowledge Bases', value: throttles.max_knowledge_bases },
      ]
    : [];

  /* usage percentages relative to throttles */
  const agentPct = throttles?.max_agents ? Math.round((data.total_agents / throttles.max_agents) * 100) : 0;
  const mobPct = throttles?.max_mobs ? Math.round((data.total_mobs / throttles.max_mobs) * 100) : 0;
  const deployPct = throttles?.max_deployed_systems
    ? Math.round((data.active_systems / throttles.max_deployed_systems) * 100)
    : 0;

  return (
    <div>
      <PageHeader title="Department Dashboard" subtitle="Overview of your department" />

      {/* ---- compact stats row ---- */}
      <div style={statsRowStyle}>
        <div style={statCellStyle}>
          <div style={counterLabel}>Users</div>
          <div style={{ fontSize: 22, fontWeight: 700, color: '#111827' }}>{data.user_count}</div>
        </div>
        <div style={statCellStyle}>
          <div style={counterLabel}>Agents</div>
          <div style={{ fontSize: 22, fontWeight: 700, color: '#1B65F1' }}>{data.total_agents}</div>
        </div>
        <div style={statCellStyle}>
          <div style={counterLabel}>MOBs</div>
          <div style={{ fontSize: 22, fontWeight: 700, color: '#22C55E' }}>{data.total_mobs}</div>
        </div>
        <div style={{ ...statCellStyle, borderRight: 'none' }}>
          <div style={counterLabel}>Active Systems</div>
          <div style={{ fontSize: 22, fontWeight: 700, color: '#F59E0B' }}>{data.active_systems}</div>
        </div>
      </div>

      {/* ---- usage gauges ---- */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 16, marginBottom: 16 }}>
        {[
          { label: 'Agent Usage', pct: agentPct, used: data.total_agents, limit: throttles?.max_agents },
          { label: 'MOB Usage', pct: mobPct, used: data.total_mobs, limit: throttles?.max_mobs },
          { label: 'Deployed Systems', pct: deployPct, used: data.active_systems, limit: throttles?.max_deployed_systems },
        ].map((g) => (
          <div key={g.label} style={panelStyle}>
            <div style={{ fontSize: 12, color: '#6b7280', marginBottom: 8 }}>{g.label}</div>
            <Progress
              percent={g.pct}
              status={g.pct >= 90 ? 'exception' : g.pct >= 70 ? 'active' : 'normal'}
              size="small"
            />
            <div style={{ fontSize: 11, color: '#9ca3af', marginTop: 4 }}>
              {g.used} / {g.limit ?? '---'}
            </div>
          </div>
        ))}
      </div>

      {/* ---- bottom row ---- */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
        {/* top users */}
        <div style={panelStyle}>
          <div style={panelTitleStyle}>Top Users by Usage</div>
          <Table
            size="small"
            columns={topUsersColumns}
            dataSource={(data.top_users ?? []).slice(0, 5)}
            pagination={false}
            rowKey="user_id"
          />
        </div>

        {/* throttle summary */}
        <div style={panelStyle}>
          <div style={panelTitleStyle}>Department Throttles (read-only)</div>
          {throttleItems.length === 0 ? (
            <div style={{ color: '#9ca3af', fontSize: 13, padding: 20, textAlign: 'center' }}>
              No throttle limits configured by global admin.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {throttleItems.map((item) => (
                <div
                  key={item.label}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    padding: '6px 12px',
                    background: '#fafafa',
                    borderRadius: 4,
                    fontSize: 13,
                  }}
                >
                  <span style={{ color: '#6b7280' }}>{item.label}</span>
                  <span style={{ fontWeight: 600, fontFamily: 'monospace' }}>
                    {item.value?.toLocaleString() ?? '---'}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default DeptDashboardPage;
