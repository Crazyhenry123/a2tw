import React from 'react';
import { Layout, Menu, Typography, Tag } from 'antd';
import type { MenuProps } from 'antd';
import {
  DashboardOutlined,
  UserOutlined,
  SafetyOutlined,
  ControlOutlined,
  ToolOutlined,
  SecurityScanOutlined,
  BarChartOutlined,
  DollarOutlined,
  DatabaseOutlined,
  SafetyCertificateOutlined,
  AppstoreOutlined,
  FileProtectOutlined,
  AuditOutlined,
  BellOutlined,
} from '@ant-design/icons';

const { Sider } = Layout;
const { Text } = Typography;

interface AdminSidebarProps {
  collapsed: boolean;
  selectedKey: string;
  onNavigate: (key: string) => void;
}

const menuItems: MenuProps['items'] = [
  { key: '/admin/dashboard', icon: <DashboardOutlined />, label: 'Dashboard' },
  { type: 'divider' },
  {
    key: 'platform',
    label: 'Platform',
    type: 'group',
    children: [
      { key: '/admin/departments', icon: <ControlOutlined />, label: 'Departments' },
      { key: '/admin/catalog', icon: <ToolOutlined />, label: 'Resource Catalog' },
      { key: '/admin/registry', icon: <AppstoreOutlined />, label: 'External Registry' },
    ],
  },
  { type: 'divider' },
  {
    key: 'users-access',
    label: 'Users & Access',
    type: 'group',
    children: [
      { key: '/admin/users', icon: <UserOutlined />, label: 'Users' },
      { key: '/admin/roles', icon: <SafetyOutlined />, label: 'Roles' },
      { key: '/admin/quotas', icon: <ControlOutlined />, label: 'Quotas' },
    ],
  },
  { type: 'divider' },
  {
    key: 'governance',
    label: 'Governance',
    type: 'group',
    children: [
      { key: '/admin/guardrails', icon: <SafetyCertificateOutlined />, label: 'Guardrails' },
      { key: '/admin/cedar-policies', icon: <FileProtectOutlined />, label: 'Cedar Policies' },
      { key: '/admin/policy-gate', icon: <AuditOutlined />, label: 'Policy Gate' },
      { key: '/admin/approvals', icon: <SafetyOutlined />, label: 'Approvals' },
      { key: '/admin/escalations', icon: <BellOutlined />, label: 'Escalations' },
      { key: '/admin/security', icon: <SecurityScanOutlined />, label: 'Security & Audit' },
      { key: '/admin/memory-quotas', icon: <DatabaseOutlined />, label: 'Memory Quotas' },
    ],
  },
  { type: 'divider' },
  {
    key: 'analytics',
    label: 'Analytics',
    type: 'group',
    children: [
      { key: '/admin/usage', icon: <BarChartOutlined />, label: 'Usage' },
      { key: '/admin/cost', icon: <DollarOutlined />, label: 'Cost' },
    ],
  },
];

export function AdminSidebar({ collapsed, selectedKey, onNavigate }: AdminSidebarProps) {
  return (
    <Sider
      width={240}
      collapsedWidth={64}
      collapsed={collapsed}
      trigger={null}
      style={{
        height: '100vh',
        position: 'fixed',
        left: 0,
        top: 0,
        bottom: 0,
        overflow: 'auto',
        background: '#0F172A',
        borderRight: '1px solid #1E293B',
      }}
    >
      {/* Logo */}
      <div
        style={{
          height: 56,
          display: 'flex',
          alignItems: 'center',
          padding: collapsed ? '0 16px' : '0 20px',
          gap: 10,
        }}
      >
        <div
          style={{
            width: 32,
            height: 32,
            borderRadius: 8,
            background: 'linear-gradient(135deg, #DC2626, #F97316)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color: '#fff',
            fontWeight: 700,
            fontSize: 14,
          }}
        >
          A2
        </div>
        {!collapsed && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Text strong style={{ fontSize: 15, color: '#F1F5F9' }}>
              Agent2TW
            </Text>
            <Tag color="red" style={{ margin: 0, fontSize: 10, lineHeight: '16px', padding: '0 4px' }}>
              ADMIN
            </Tag>
          </div>
        )}
      </div>

      <Menu
        mode="inline"
        selectedKeys={[selectedKey]}
        items={menuItems}
        style={{
          border: 'none',
          background: 'transparent',
        }}
        theme="dark"
        onClick={({ key }) => onNavigate(key)}
      />
    </Sider>
  );
}
