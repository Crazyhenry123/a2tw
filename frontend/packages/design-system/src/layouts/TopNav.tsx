import React from 'react';
import { Layout, Badge, Avatar, Dropdown, Space, Button, Input, Switch } from 'antd';
import {
  BellOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  UserOutlined,
  LogoutOutlined,
  MoonOutlined,
  SunOutlined,
  SearchOutlined,
} from '@ant-design/icons';

const { Header } = Layout;

interface TopNavProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  userName: string;
  unreadCount: number;
  darkMode: boolean;
  onToggleTheme: () => void;
  onNotificationsClick: () => void;
  onProfileClick: () => void;
  onLogout: () => void;
}

export function TopNav({
  collapsed,
  onToggleCollapse,
  userName,
  unreadCount,
  darkMode,
  onToggleTheme,
  onNotificationsClick,
  onProfileClick,
  onLogout,
}: TopNavProps) {
  return (
    <Header
      style={{
        padding: '0 24px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        borderBottom: '1px solid var(--ant-color-border)',
        height: 56,
        lineHeight: '56px',
      }}
    >
      <Space>
        <Button
          type="text"
          icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
          onClick={onToggleCollapse}
        />
        <Input
          placeholder="Search..."
          prefix={<SearchOutlined />}
          style={{ width: 280, borderRadius: 20 }}
          allowClear
        />
      </Space>

      <Space size={16}>
        <Switch
          checked={darkMode}
          onChange={onToggleTheme}
          checkedChildren={<MoonOutlined />}
          unCheckedChildren={<SunOutlined />}
        />
        <Badge count={unreadCount} size="small">
          <Button
            type="text"
            icon={<BellOutlined style={{ fontSize: 18 }} />}
            onClick={onNotificationsClick}
          />
        </Badge>
        <Dropdown
          menu={{
            items: [
              { key: 'profile', icon: <UserOutlined />, label: 'Profile', onClick: onProfileClick },
              { type: 'divider' },
              { key: 'logout', icon: <LogoutOutlined />, label: 'Sign Out', onClick: onLogout },
            ],
          }}
          trigger={['click']}
        >
          <Space style={{ cursor: 'pointer' }}>
            <Avatar size={32} icon={<UserOutlined />} />
            <span>{userName}</span>
          </Space>
        </Dropdown>
      </Space>
    </Header>
  );
}
