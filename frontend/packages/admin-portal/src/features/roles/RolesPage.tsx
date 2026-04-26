import React, { useState } from 'react';
import { Table, Button, Modal, Form, Input, InputNumber, Select, Checkbox, message, Spin } from 'antd';
import { PlusOutlined, LockOutlined } from '@ant-design/icons';
import { useAdminRoles, useCreateRole } from '@a2tw/api-client';
import { PageHeader } from '@a2tw/design-system';

import type { ColumnsType } from 'antd/es/table';

/* ---- permission groups ---- */
const PERMISSION_GROUPS: Record<string, string[]> = {
  Agents: ['agents:read', 'agents:write'],
  Skills: ['skills:read', 'skills:write'],
  MOBs: ['mobs:read', 'mobs:write'],
  Workspaces: ['workspaces:read', 'workspaces:write'],
  Credentials: ['credentials:read', 'credentials:write'],
  Users: ['users:read', 'users:write'],
  Roles: ['roles:read', 'roles:write'],
  Quotas: ['quotas:read', 'quotas:write'],
  Audit: ['audit:read'],
  Billing: ['billing:read', 'billing:write'],
  Deployments: ['deployments:read', 'deployments:write'],
  Settings: ['settings:read', 'settings:write'],
};

interface RoleRecord {
  id: string;
  name: string;
  level: number;
  permissions: string[];
  is_system: boolean;
  user_count?: number;
}

interface CreateRoleForm {
  name: string;
  level: number;
  permissions: string[];
}

const dotStyle = (color: string): React.CSSProperties => ({
  display: 'inline-block',
  width: 8,
  height: 8,
  borderRadius: '50%',
  background: color,
  marginRight: 6,
});

function RolesPage() {
  const [selectedRoleId, setSelectedRoleId] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [form] = Form.useForm<CreateRoleForm>();

  const { data: rolesData, isLoading } = useAdminRoles();
  const createRole = useCreateRole();

  const roles = (rolesData ?? []) as RoleRecord[];
  const selectedRole = roles.find((r) => r.id === selectedRoleId) ?? null;

  const handleCreate = () => {
    form.validateFields().then((values) => {
      createRole.mutate(values, {
        onSuccess: () => {
          message.success('Role created');
          setModalOpen(false);
          form.resetFields();
        },
        onError: () => message.error('Failed to create role'),
      });
    });
  };

  const columns: ColumnsType<RoleRecord> = [
    {
      title: 'Name',
      dataIndex: 'name',
      key: 'name',
      render: (name: string, record: RoleRecord) => (
        <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          {record.is_system && <LockOutlined style={{ color: '#9ca3af', fontSize: 12 }} />}
          <span style={{ fontWeight: selectedRoleId === record.id ? 600 : 400 }}>{name}</span>
        </span>
      ),
    },
    {
      title: 'Level',
      dataIndex: 'level',
      key: 'level',
      width: 60,
      sorter: (a, b) => a.level - b.level,
    },
    {
      title: 'Users',
      dataIndex: 'user_count',
      key: 'user_count',
      width: 60,
      render: (v: number | undefined) => v ?? '-',
    },
    {
      title: '',
      key: 'badge',
      width: 70,
      render: (_: unknown, record: RoleRecord) =>
        record.is_system ? (
          <span
            style={{
              fontSize: 11,
              background: '#fef3c7',
              color: '#92400e',
              padding: '1px 8px',
              borderRadius: 3,
            }}
          >
            System
          </span>
        ) : null,
    },
  ];

  return (
    <div>
      <PageHeader title="Role Management" subtitle="Define roles and assign permissions" />

      {/* ---- toolbar ---- */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 0', marginBottom: 4 }}>
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setModalOpen(true)}>
          Create Role
        </Button>
        <div style={{ flex: 1 }} />
        <span style={{ fontSize: 13, color: '#6b7280' }}>{roles.length} roles</span>
      </div>

      {/* ---- split layout ---- */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, minHeight: 420 }}>
        {/* left: roles table */}
        <div style={{ background: '#fff', border: '1px solid #f0f0f0', borderRadius: 6 }}>
          {isLoading ? (
            <div style={{ display: 'flex', justifyContent: 'center', padding: 60 }}>
              <Spin />
            </div>
          ) : (
            <Table<RoleRecord>
              rowKey="id"
              size="small"
              columns={columns}
              dataSource={roles}
              pagination={false}
              onRow={(record) => ({
                onClick: () => setSelectedRoleId(record.id),
                style: {
                  cursor: 'pointer',
                  background: selectedRoleId === record.id ? '#f0f5ff' : undefined,
                },
              })}
            />
          )}
        </div>

        {/* right: role detail */}
        <div
          style={{
            background: '#fff',
            border: '1px solid #f0f0f0',
            borderRadius: 6,
            padding: 20,
            overflowY: 'auto',
          }}
        >
          {selectedRole ? (
            <>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 16 }}>
                <h3 style={{ margin: 0, fontSize: 16 }}>{selectedRole.name}</h3>
                {selectedRole.is_system && (
                  <span style={{ fontSize: 11, background: '#fef3c7', color: '#92400e', padding: '1px 8px', borderRadius: 3 }}>
                    System
                  </span>
                )}
              </div>

              <div style={{ fontSize: 13, color: '#6b7280', marginBottom: 4 }}>
                Level: <strong>{selectedRole.level}</strong>
              </div>
              <div style={{ fontSize: 13, color: '#6b7280', marginBottom: 16 }}>
                Users assigned: <strong>{selectedRole.user_count ?? '-'}</strong>
              </div>

              <div style={{ fontSize: 13, fontWeight: 600, color: '#374151', marginBottom: 12, textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                Permissions
              </div>

              {Object.entries(PERMISSION_GROUPS).map(([group, perms]) => (
                <div key={group} style={{ marginBottom: 12 }}>
                  <div style={{ fontSize: 12, fontWeight: 600, color: '#6b7280', marginBottom: 4 }}>
                    {group}
                  </div>
                  {perms.map((perm) => {
                    const has = (selectedRole.permissions ?? []).includes(perm);
                    return (
                      <div key={perm} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '2px 0' }}>
                        <Checkbox checked={has} disabled />
                        <span style={{ fontSize: 13, color: has ? '#111827' : '#9ca3af' }}>{perm}</span>
                      </div>
                    );
                  })}
                </div>
              ))}
            </>
          ) : (
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', color: '#9ca3af', fontSize: 14 }}>
              Select a role to view details
            </div>
          )}
        </div>
      </div>

      {/* ---- create modal ---- */}
      <Modal
        title="Create Role"
        open={modalOpen}
        onOk={handleCreate}
        onCancel={() => { setModalOpen(false); form.resetFields(); }}
        confirmLoading={createRole.isPending}
        okText="Create"
      >
        <Form<CreateRoleForm> form={form} layout="vertical" requiredMark={false}>
          <Form.Item name="name" label="Role Name" rules={[{ required: true, message: 'Required' }]}>
            <Input placeholder="e.g. Department Admin" />
          </Form.Item>
          <Form.Item name="level" label="Level" rules={[{ required: true, message: 'Required' }]} extra="Lower = higher privilege (0 = super admin)">
            <InputNumber min={0} max={100} style={{ width: '100%' }} placeholder="e.g. 2" />
          </Form.Item>
          <Form.Item name="permissions" label="Permissions" rules={[{ required: true, message: 'Select at least one' }]}>
            <Select
              mode="multiple"
              placeholder="Select permissions"
              options={Object.values(PERMISSION_GROUPS)
                .flat()
                .map((p) => ({ value: p, label: p }))}
            />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}

export default RolesPage;
