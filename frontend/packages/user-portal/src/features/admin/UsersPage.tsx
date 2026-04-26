import React, { useState, useMemo } from 'react';
import { Table, Input, Select, Button, Dropdown, message, Spin } from 'antd';
import {
  SearchOutlined,
  DownloadOutlined,
  DownOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { useAdminUsers, useAssignRole, useAdminRoles, apiClient } from '@a2tw/api-client';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { PageHeader } from '@a2tw/design-system';

import type { ColumnsType } from 'antd/es/table';

interface UserRecord {
  id: string;
  email: string;
  display_name: string;
  department: string;
  role_name: string;
  role_level: number;
  status: string;
  created_at?: string;
  updated_at?: string;
}

/* ---- helpers ---- */
const dotStyle = (color: string): React.CSSProperties => ({
  display: 'inline-block',
  width: 8,
  height: 8,
  borderRadius: '50%',
  background: color,
  marginRight: 6,
});

function UsersPage() {
  const [search, setSearch] = useState('');
  const [departmentFilter, setDepartmentFilter] = useState<string | undefined>();
  const [roleFilter, setRoleFilter] = useState<string | undefined>();
  const [statusFilter, setStatusFilter] = useState<string | undefined>();
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [page, setPage] = useState(1);
  const pageSize = 25;
  const queryClient = useQueryClient();

  const { data: usersData, isLoading } = useAdminUsers({
    search: search || undefined,
    department: departmentFilter,
    status: statusFilter,
    role: roleFilter,
    offset: (page - 1) * pageSize,
    limit: pageSize,
  });
  const { data: rolesData } = useAdminRoles();
  const assignRole = useAssignRole();

  const items = usersData?.items ?? [];

  /* derive filter options */
  const departments = useMemo(
    () => [...new Set(items.map((u: any) => u.department).filter(Boolean))],
    [items],
  );

  const statusMutation = useMutation({
    mutationFn: ({ userId, status }: { userId: string; status: string }) =>
      apiClient.patch(`/api/v1/admin/users/${userId}/status`, { status }).then((r) => r.data),
    onSuccess: () => {
      message.success('User status updated');
      queryClient.invalidateQueries({ queryKey: ['admin', 'users'] });
    },
    onError: () => message.error('Failed to update user status'),
  });

  const handleStatusChange = (userId: string, newStatus: string) => {
    statusMutation.mutate({ userId, status: newStatus });
  };

  const handleRoleChange = (userId: string, roleId: string) => {
    assignRole.mutate(
      { userId, roleId },
      {
        onSuccess: () => message.success('Role updated'),
        onError: () => message.error('Failed to update role'),
      },
    );
  };

  const handleBulkRoleChange = (roleId: string) => {
    selectedRowKeys.forEach((uid) => handleRoleChange(uid as string, roleId));
    setSelectedRowKeys([]);
  };

  const handleExport = () => {
    message.info('CSV export started');
  };

  /* All filtering is done server-side */
  const filteredItems = items as UserRecord[];

  const columns: ColumnsType<UserRecord> = [
    {
      title: 'User',
      key: 'user',
      width: 220,
      render: (_: unknown, record: UserRecord) => (
        <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span
            style={{
              width: 28,
              height: 28,
              borderRadius: '50%',
              background: '#e5e7eb',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: 12,
              flexShrink: 0,
            }}
          >
            <UserOutlined style={{ color: '#6b7280' }} />
          </span>
          <span style={{ lineHeight: 1.3 }}>
            <div style={{ fontWeight: 500, fontSize: 13 }}>{record.display_name || '-'}</div>
          </span>
        </span>
      ),
    },
    { title: 'Email', dataIndex: 'email', key: 'email', ellipsis: true },
    { title: 'Department', dataIndex: 'department', key: 'department', width: 130 },
    {
      title: 'Role',
      dataIndex: 'role_name',
      key: 'role_name',
      width: 140,
      render: (role: string) => (
        <span style={{ display: 'flex', alignItems: 'center' }}>
          <span style={dotStyle('#1B65F1')} />
          {role || '-'}
        </span>
      ),
    },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (status: string) => (
        <span style={{ display: 'flex', alignItems: 'center' }}>
          <span style={dotStyle(status === 'active' ? '#22C55E' : '#EF4444')} />
          {status}
        </span>
      ),
    },
    {
      title: 'Created',
      dataIndex: 'created_at',
      key: 'created_at',
      width: 110,
      render: (v: string) => (v ? new Date(v).toLocaleDateString() : '-'),
    },
    {
      title: 'Last Updated',
      dataIndex: 'updated_at',
      key: 'updated_at',
      width: 110,
      render: (v: string) => (v ? new Date(v).toLocaleDateString() : '-'),
    },
    {
      title: 'Actions',
      key: 'actions',
      width: 120,
      render: (_: unknown, record: UserRecord) => (
        <Dropdown
          menu={{
            items: [
              {
                key: 'role',
                label: 'Change Role',
                children: (rolesData ?? []).map((r: any) => ({
                  key: r.id,
                  label: r.name,
                  onClick: () => handleRoleChange(record.id, r.id),
                })),
              },
              { key: 'suspend', label: record.status === 'active' ? 'Suspend' : 'Activate',
                onClick: () => handleStatusChange(record.id, record.status === 'active' ? 'suspended' : 'active') },
              { key: 'deactivate', label: 'Deactivate', danger: true,
                onClick: () => handleStatusChange(record.id, 'deactivated') },
            ],
          }}
          trigger={['click']}
        >
          <Button size="small">
            Actions <DownOutlined />
          </Button>
        </Dropdown>
      ),
    },
  ];

  return (
    <div>
      <PageHeader title="User Management" subtitle="Manage platform users, roles, and access" />

      {/* ---- toolbar ---- */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 8,
          padding: '10px 0',
          marginBottom: 4,
          flexWrap: 'wrap',
        }}
      >
        <Input
          placeholder="Search users..."
          prefix={<SearchOutlined />}
          allowClear
          style={{ width: 220 }}
          value={search}
          onChange={(e) => { setSearch(e.target.value); setPage(1); }}
        />
        <Select
          allowClear
          placeholder="Department"
          style={{ width: 150 }}
          value={departmentFilter}
          onChange={(v) => { setDepartmentFilter(v); setPage(1); }}
          options={departments.map((d: string) => ({ value: d, label: d }))}
        />
        <Select
          allowClear
          placeholder="Role"
          style={{ width: 140 }}
          value={roleFilter}
          onChange={(v) => { setRoleFilter(v); setPage(1); }}
          options={(rolesData ?? []).map((r: any) => ({ value: r.name, label: r.name }))}
        />
        <Select
          allowClear
          placeholder="Status"
          style={{ width: 120 }}
          value={statusFilter}
          onChange={(v) => { setStatusFilter(v); setPage(1); }}
          options={[
            { value: 'active', label: 'Active' },
            { value: 'suspended', label: 'Suspended' },
            { value: 'inactive', label: 'Inactive' },
          ]}
        />

        <div style={{ flex: 1 }} />

        {selectedRowKeys.length > 0 && (
          <Dropdown
            menu={{
              items: (rolesData ?? []).map((r: any) => ({
                key: r.id,
                label: r.name,
                onClick: () => handleBulkRoleChange(r.id),
              })),
            }}
            trigger={['click']}
          >
            <Button>
              Change Role ({selectedRowKeys.length}) <DownOutlined />
            </Button>
          </Dropdown>
        )}

        <Button icon={<DownloadOutlined />} onClick={handleExport}>
          Export CSV
        </Button>
      </div>

      {/* ---- table ---- */}
      {isLoading ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 60 }}>
          <Spin />
        </div>
      ) : (
        <Table<UserRecord>
          rowKey="id"
          size="small"
          columns={columns}
          dataSource={filteredItems}
          rowSelection={{
            selectedRowKeys,
            onChange: setSelectedRowKeys,
          }}
          pagination={{
            current: page,
            pageSize,
            total: usersData?.total ?? 0,
            onChange: (p) => setPage(p),
            showSizeChanger: false,
            showTotal: (total) => `${total} users`,
            size: 'small',
          }}
          style={{ background: '#fff' }}
        />
      )}
    </div>
  );
}

export default UsersPage;
