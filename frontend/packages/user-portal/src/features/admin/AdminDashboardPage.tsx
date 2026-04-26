import React from 'react';
import { Spin, Table } from 'antd';
import {
  AreaChart,
  Area,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts';
import {
  useAdminUsers,
  useAdminRoles,
  useUsageAnalytics,
  useCostSummary,
} from '@a2tw/api-client';
import { PageHeader } from '@a2tw/design-system';

/* ---------- mock data ---------- */
const mockActivityData = [
  { day: 'Mon', activity: 142 },
  { day: 'Tue', activity: 218 },
  { day: 'Wed', activity: 195 },
  { day: 'Thu', activity: 274 },
  { day: 'Fri', activity: 310 },
  { day: 'Sat', activity: 98 },
  { day: 'Sun', activity: 64 },
];

const mockResourceData = [
  { name: 'Agents', value: 34 },
  { name: 'MOBs', value: 12 },
  { name: 'Workspaces', value: 8 },
  { name: 'Deployed', value: 19 },
];
const PIE_COLORS = ['#1B65F1', '#22C55E', '#F59E0B', '#EF4444'];

const mockRecentUsers = [
  { key: '1', email: 'alice@acme.com', department: 'Engineering', role: 'Admin', lastLogin: '2 hours ago' },
  { key: '2', email: 'bob@acme.com', department: 'Marketing', role: 'Member', lastLogin: '5 hours ago' },
  { key: '3', email: 'carol@acme.com', department: 'Sales', role: 'Viewer', lastLogin: '1 day ago' },
  { key: '4', email: 'dave@acme.com', department: 'Operations', role: 'Member', lastLogin: '2 days ago' },
  { key: '5', email: 'eve@acme.com', department: 'Finance', role: 'Admin', lastLogin: '3 days ago' },
];

const mockPendingActions = [
  { id: '1', label: 'Skill approval: NLP Parser v2', type: 'skill' },
  { id: '2', label: 'Quota alert: Engineering at 92%', type: 'quota' },
  { id: '3', label: 'Security finding: 3 failed logins', type: 'security' },
  { id: '4', label: 'Skill approval: Data Connector', type: 'skill' },
  { id: '5', label: 'Quota alert: Marketing at 85%', type: 'quota' },
];

/* ---------- styles ---------- */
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

/* ---------- component ---------- */
function DashboardPage() {
  const { data: usersData, isLoading: usersLoading } = useAdminUsers();
  const { data: rolesData, isLoading: rolesLoading } = useAdminRoles();
  const { data: usageData, isLoading: usageLoading } = useUsageAnalytics();
  const { data: costData, isLoading: costLoading } = useCostSummary();

  const isLoading = usersLoading || rolesLoading || usageLoading || costLoading;

  if (isLoading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', padding: 80 }}>
        <Spin size="large" />
      </div>
    );
  }

  const departments = new Set(
    (usersData?.items ?? []).map((u: any) => u.department).filter(Boolean),
  );

  const totalUsers = usersData?.total ?? 0;
  const activeRoles = rolesData?.length ?? 0;
  const monthlyCost = costData?.total_cost_usd ?? 0;
  const deptCount = departments.size;

  const recentUsersColumns = [
    { title: 'Email', dataIndex: 'email', key: 'email', ellipsis: true },
    { title: 'Department', dataIndex: 'department', key: 'department' },
    { title: 'Role', dataIndex: 'role', key: 'role' },
    { title: 'Last Login', dataIndex: 'lastLogin', key: 'lastLogin' },
  ];

  return (
    <div>
      <PageHeader title="Admin Console" subtitle="Platform overview and pending actions" />

      {/* ---- compact stats row ---- */}
      <div style={statsRowStyle}>
        <div style={statCellStyle}>
          <div style={{ fontSize: 11, color: '#9ca3af', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Users</div>
          <div style={{ fontSize: 22, fontWeight: 700, color: '#111827' }}>{totalUsers}</div>
        </div>
        <div style={statCellStyle}>
          <div style={{ fontSize: 11, color: '#9ca3af', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Roles</div>
          <div style={{ fontSize: 22, fontWeight: 700, color: '#111827' }}>{activeRoles}</div>
        </div>
        <div style={statCellStyle}>
          <div style={{ fontSize: 11, color: '#9ca3af', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Monthly Cost</div>
          <div style={{ fontSize: 22, fontWeight: 700, color: '#111827' }}>${monthlyCost.toFixed(2)}</div>
        </div>
        <div style={{ ...statCellStyle, borderRight: 'none' }}>
          <div style={{ fontSize: 11, color: '#9ca3af', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Departments</div>
          <div style={{ fontSize: 22, fontWeight: 700, color: '#111827' }}>{deptCount}</div>
        </div>
      </div>

      {/* ---- charts row ---- */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, marginBottom: 16 }}>
        <div style={panelStyle}>
          <div style={panelTitleStyle}>Platform Activity (7 days)</div>
          <ResponsiveContainer width="100%" height={240}>
            <AreaChart data={mockActivityData} margin={{ top: 4, right: 12, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f3f4f6" />
              <XAxis dataKey="day" tick={{ fontSize: 12 }} />
              <YAxis tick={{ fontSize: 12 }} />
              <Tooltip />
              <Area type="monotone" dataKey="activity" stroke="#1B65F1" fill="#1B65F1" fillOpacity={0.15} strokeWidth={2} />
            </AreaChart>
          </ResponsiveContainer>
        </div>

        <div style={panelStyle}>
          <div style={panelTitleStyle}>Resources by Type</div>
          <ResponsiveContainer width="100%" height={240}>
            <PieChart>
              <Pie data={mockResourceData} cx="50%" cy="50%" innerRadius={50} outerRadius={90} dataKey="value" nameKey="name" label={({ name, value }) => `${name}: ${value}`}>
                {mockResourceData.map((_, idx) => (
                  <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                ))}
              </Pie>
              <Tooltip />
            </PieChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* ---- bottom row ---- */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
        <div style={panelStyle}>
          <div style={panelTitleStyle}>Recent Users</div>
          <Table
            size="small"
            columns={recentUsersColumns}
            dataSource={mockRecentUsers}
            pagination={false}
            rowKey="key"
          />
        </div>

        <div style={panelStyle}>
          <div style={panelTitleStyle}>Pending Actions</div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {mockPendingActions.map((item) => (
              <div
                key={item.id}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  padding: '8px 12px',
                  background: '#fafafa',
                  borderRadius: 4,
                  fontSize: 13,
                }}
              >
                <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <span
                    style={{
                      width: 8,
                      height: 8,
                      borderRadius: '50%',
                      background:
                        item.type === 'security' ? '#EF4444' : item.type === 'quota' ? '#F59E0B' : '#1B65F1',
                    }}
                  />
                  {item.label}
                </span>
                <button
                  style={{
                    border: '1px solid #d1d5db',
                    background: '#fff',
                    borderRadius: 4,
                    padding: '2px 10px',
                    cursor: 'pointer',
                    fontSize: 12,
                  }}
                >
                  Review
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export default DashboardPage;
