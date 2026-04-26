import React from 'react';
import { Layout, Menu, Typography } from 'antd';
import type { MenuProps } from 'antd';
import {
  DashboardOutlined,
  RocketOutlined,
  RobotOutlined,
  TeamOutlined,
  AppstoreOutlined,
  KeyOutlined,
  SafetyCertificateOutlined,
  FileSearchOutlined,
  DollarOutlined,
  BulbOutlined,
  DatabaseOutlined,
  AuditOutlined,
  FileProtectOutlined,
  LineChartOutlined,
} from '@ant-design/icons';

const { Sider } = Layout;
const { Text } = Typography;

interface SidebarProps {
  collapsed: boolean;
  selectedKey: string;
  onNavigate: (key: string) => void;
}

const menuItems: MenuProps['items'] = [
  { key: '/dashboard', icon: <DashboardOutlined />, label: 'Dashboard' },
  { type: 'divider' },
  {
    key: 'inception',
    label: 'Inception',
    type: 'group',
    children: [
      { key: '/autopilot', icon: <RocketOutlined />, label: 'Autopilot' },
    ],
  },
  { type: 'divider' },
  {
    key: 'construction',
    label: 'Construction',
    type: 'group',
    children: [
      { key: '/personas', icon: <RobotOutlined />, label: 'Personas' },
      { key: '/teams', icon: <TeamOutlined />, label: 'MOBs' },
      { key: '/workspaces', icon: <AppstoreOutlined />, label: 'Workspaces' },
      { key: '/data-sources', icon: <DatabaseOutlined />, label: 'Data Sources' },
    ],
  },
  { type: 'divider' },
  {
    key: 'operations',
    label: 'Operations',
    type: 'group',
    children: [
      { key: '/monitoring', icon: <LineChartOutlined />, label: 'Monitoring' },
      { key: '/logs', icon: <FileSearchOutlined />, label: 'Logs' },
      { key: '/costs', icon: <DollarOutlined />, label: 'Costs' },
      { key: '/memory', icon: <BulbOutlined />, label: 'Memory' },
      { key: '/policy-gate', icon: <AuditOutlined />, label: 'Policy Gate' },
      { key: '/cedar-policies', icon: <FileProtectOutlined />, label: 'Cedar Policies' },
    ],
  },
  { type: 'divider' },
  {
    key: 'assets',
    label: 'Assets',
    type: 'group',
    children: [
      { key: '/credentials', icon: <KeyOutlined />, label: 'Credentials' },
      { key: '/resources', icon: <AppstoreOutlined />, label: 'Resource Catalog' },
      { key: '/guardrails', icon: <SafetyCertificateOutlined />, label: 'Guardrails' },
    ],
  },
];

export function Sidebar({ collapsed, selectedKey, onNavigate }: SidebarProps) {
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
        borderRight: '1px solid var(--ant-color-border)',
        overflow: 'auto',
      }}
    >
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
            background: 'linear-gradient(135deg, #1B65F1, #6366F1)',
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
          <Text strong style={{ fontSize: 15 }}>
            Agent2TheWorld
          </Text>
        )}
      </div>
      <Menu
        mode="inline"
        selectedKeys={[selectedKey]}
        items={menuItems}
        style={{ border: 'none' }}
        onClick={({ key }) => onNavigate(key)}
      />
    </Sider>
  );
}
