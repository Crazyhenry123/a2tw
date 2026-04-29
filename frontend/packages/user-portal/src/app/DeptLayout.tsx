import React from 'react';
import { Outlet, useNavigate, useLocation, Navigate } from 'react-router-dom';
import { Layout, Menu, Typography, Tag, Badge, Avatar, Dropdown, Space, Button, Input, Switch } from 'antd';
import type { MenuProps } from 'antd';
import {
  DashboardOutlined, UserOutlined, AppstoreOutlined, BookOutlined,
  SafetyCertificateOutlined, MenuFoldOutlined, MenuUnfoldOutlined,
  BellOutlined, LogoutOutlined, MoonOutlined, SunOutlined, SearchOutlined,
  FileProtectOutlined, AuditOutlined, ApiOutlined, ToolOutlined,
} from '@ant-design/icons';
import { useUnreadCount } from '@a2tw/api-client';
import { useAppStore } from './store';

const { Sider, Header, Content } = Layout;
const { Text } = Typography;

const deptMenuItems: MenuProps['items'] = [
  { key: '/dept/dashboard', icon: <DashboardOutlined />, label: 'Overview' },
  { type: 'divider' },
  {
    key: 'manage',
    label: 'Manage',
    type: 'group',
    children: [
      { key: '/dept/users', icon: <UserOutlined />, label: 'Users & Quotas' },
      { key: '/dept/gateway', icon: <ApiOutlined />, label: 'Gateway Status' },
      { key: '/dept/resources', icon: <AppstoreOutlined />, label: 'Resources' },
      { key: '/dept/knowledge-bases', icon: <BookOutlined />, label: 'Knowledge Bases' },
      { key: '/dept/workstation', icon: <ToolOutlined />, label: 'Workstation' },
      { key: '/dept/skills', icon: <SafetyCertificateOutlined />, label: 'Skill Approval' },
    ],
  },
  { type: 'divider' },
  {
    key: 'governance',
    label: 'Governance',
    type: 'group',
    children: [
      { key: '/dept/cedar-policies', icon: <FileProtectOutlined />, label: 'Cedar Policies' },
      { key: '/dept/policy-gate', icon: <AuditOutlined />, label: 'Policy Gate' },
      { key: '/dept/escalations', icon: <BellOutlined />, label: 'Escalations' },
    ],
  },
];

export function DeptLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, darkMode, sidebarCollapsed, toggleDarkMode, toggleSidebar, logout } = useAppStore();
  const { data: unreadData } = useUnreadCount();

  if (!user) return <Navigate to="/login" replace />;
  if (user.role_level > 1) return <Navigate to="/dashboard" replace />;

  const siderWidth = sidebarCollapsed ? 64 : 240;
  const segments = location.pathname.split('/');
  const selectedKey = segments.length >= 3 ? `/${segments[1]}/${segments[2]}` : '/dept/dashboard';

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider
        width={240} collapsedWidth={64} collapsed={sidebarCollapsed} trigger={null}
        style={{ height: '100vh', position: 'fixed', left: 0, top: 0, bottom: 0, overflow: 'auto',
          background: '#1A1A2E', borderRight: '1px solid #2A2A4A' }}
      >
        <div style={{ height: 56, display: 'flex', alignItems: 'center', padding: sidebarCollapsed ? '0 16px' : '0 20px', gap: 10 }}>
          <div style={{ width: 32, height: 32, borderRadius: 8, background: 'linear-gradient(135deg, #7C3AED, #A78BFA)',
            display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#fff', fontWeight: 700, fontSize: 14 }}>
            A2
          </div>
          {!sidebarCollapsed && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Text strong style={{ fontSize: 14, color: '#E5E7EB' }}>Agent2TW</Text>
              <Tag color="purple" style={{ margin: 0, fontSize: 10, lineHeight: '16px', padding: '0 4px' }}>DEPT</Tag>
            </div>
          )}
        </div>
        {!sidebarCollapsed && (
          <div style={{ padding: '4px 20px 12px', borderBottom: '1px solid #2A2A4A' }}>
            <Text style={{ color: '#A78BFA', fontSize: 12 }}>{user.department || 'Department'}</Text>
          </div>
        )}
        <Menu mode="inline" selectedKeys={[selectedKey]} items={deptMenuItems}
          style={{ border: 'none', background: 'transparent' }} theme="dark"
          onClick={({ key }) => navigate(key)} />
      </Sider>

      <Layout style={{ marginLeft: siderWidth, transition: 'margin-left 0.2s' }}>
        <Header style={{ padding: '0 24px', display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          borderBottom: '1px solid var(--ant-color-border)', height: 56, lineHeight: '56px' }}>
          <Space>
            <Button type="text" icon={sidebarCollapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />} onClick={toggleSidebar} />
            <Input placeholder="Search..." prefix={<SearchOutlined />} style={{ width: 280, borderRadius: 20 }} allowClear />
            <Tag color="purple">Department Admin</Tag>
          </Space>
          <Space size={16}>
            <Switch checked={darkMode} onChange={toggleDarkMode} checkedChildren={<MoonOutlined />} unCheckedChildren={<SunOutlined />} />
            <Badge count={unreadData?.unread_count ?? 0} size="small">
              <Button type="text" icon={<BellOutlined style={{ fontSize: 18 }} />} />
            </Badge>
            <Dropdown menu={{ items: [
              { key: 'dept', label: <Tag color="purple">{user.department} — {user.role}</Tag>, disabled: true },
              { type: 'divider' },
              { key: 'logout', icon: <LogoutOutlined />, label: 'Sign Out', onClick: () => { logout(); navigate('/login'); } },
            ]}} trigger={['click']}>
              <Space style={{ cursor: 'pointer' }}>
                <Avatar size={32} icon={<UserOutlined />} style={{ backgroundColor: '#7C3AED' }} />
                <span>{user.display_name}</span>
              </Space>
            </Dropdown>
          </Space>
        </Header>
        <Content style={{ padding: 24, minHeight: 'calc(100vh - 56px)', overflow: 'auto' }}>
          <div style={{ maxWidth: 1400, margin: '0 auto' }}><Outlet /></div>
        </Content>
      </Layout>
    </Layout>
  );
}
