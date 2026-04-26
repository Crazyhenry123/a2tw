import React from 'react';
import { Outlet, useNavigate, useLocation } from 'react-router-dom';
import { Layout, Badge, Avatar, Dropdown, Space, Button, Input, Switch, Tag } from 'antd';
import {
  BellOutlined, MenuFoldOutlined, MenuUnfoldOutlined, UserOutlined,
  LogoutOutlined, MoonOutlined, SunOutlined, SearchOutlined, CrownOutlined,
} from '@ant-design/icons';
import { useUnreadCount } from '@a2tw/api-client';
import { AdminSidebar } from './AdminSidebar';
import { useAdminStore } from './store';

const { Header, Content } = Layout;

export function AdminLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, darkMode, sidebarCollapsed, toggleDarkMode, toggleSidebar, logout } = useAdminStore();
  const { data: unreadData } = useUnreadCount();

  const siderWidth = sidebarCollapsed ? 64 : 240;
  const segments = location.pathname.split('/');
  const selectedKey = segments.length >= 3 ? `/${segments[1]}/${segments[2]}` : '/admin/dashboard';

  const handleLogout = () => {
    logout();
    navigate('/admin/login');
  };

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <AdminSidebar collapsed={sidebarCollapsed} selectedKey={selectedKey} onNavigate={(key) => navigate(key)} />
      <Layout style={{ marginLeft: siderWidth, transition: 'margin-left 0.2s' }}>
        {/* Admin header — distinct from user portal */}
        <Header
          style={{
            padding: '0 24px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            borderBottom: '1px solid var(--ant-color-border)',
            height: 56,
            lineHeight: '56px',
            background: darkMode ? '#1E1E2E' : '#FFFFFF',
          }}
        >
          <Space>
            <Button type="text" icon={sidebarCollapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />} onClick={toggleSidebar} />
            <Input placeholder="Search..." prefix={<SearchOutlined />} style={{ width: 280, borderRadius: 20 }} allowClear />
            <Tag color="red" icon={<CrownOutlined />} style={{ marginLeft: 8 }}>
              Administration
            </Tag>
          </Space>

          <Space size={16}>
            <Switch checked={darkMode} onChange={toggleDarkMode} checkedChildren={<MoonOutlined />} unCheckedChildren={<SunOutlined />} />
            <Badge count={unreadData?.unread_count ?? 0} size="small">
              <Button type="text" icon={<BellOutlined style={{ fontSize: 18 }} />} onClick={() => navigate('/admin/dashboard')} />
            </Badge>
            <Dropdown
              menu={{
                items: [
                  { key: 'role', label: <Tag color="red">{user?.role || 'admin'}</Tag>, disabled: true },
                  { type: 'divider' },
                  { key: 'user-portal', label: 'Switch to User Portal', onClick: () => window.open('/', '_blank') },
                  { type: 'divider' },
                  { key: 'logout', icon: <LogoutOutlined />, label: 'Sign Out', onClick: handleLogout },
                ],
              }}
              trigger={['click']}
            >
              <Space style={{ cursor: 'pointer' }}>
                <Avatar size={32} icon={<CrownOutlined />} style={{ backgroundColor: '#DC2626' }} />
                <span>{user?.display_name || 'Admin'}</span>
              </Space>
            </Dropdown>
          </Space>
        </Header>

        <Content style={{ padding: 24, minHeight: 'calc(100vh - 56px)', overflow: 'auto' }}>
          <div style={{ maxWidth: 1400, margin: '0 auto' }}>
            <Outlet />
          </div>
        </Content>
      </Layout>
    </Layout>
  );
}
