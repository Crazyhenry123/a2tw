import React from 'react';
import { Layout } from 'antd';
import { Sidebar } from './Sidebar';
import { TopNav } from './TopNav';

const { Content } = Layout;

interface AppShellProps {
  children: React.ReactNode;
  collapsed: boolean;
  onToggleCollapse: () => void;
  selectedKey: string;
  onNavigate: (key: string) => void;
  userName: string;
  unreadCount: number;
  darkMode: boolean;
  onToggleTheme: () => void;
  onNotificationsClick: () => void;
  onProfileClick: () => void;
  onLogout: () => void;
}

export function AppShell({
  children,
  collapsed,
  onToggleCollapse,
  selectedKey,
  onNavigate,
  userName,
  unreadCount,
  darkMode,
  onToggleTheme,
  onNotificationsClick,
  onProfileClick,
  onLogout,
}: AppShellProps) {
  const siderWidth = collapsed ? 64 : 240;

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sidebar collapsed={collapsed} selectedKey={selectedKey} onNavigate={onNavigate} />
      <Layout style={{ marginLeft: siderWidth, transition: 'margin-left 0.2s' }}>
        <TopNav
          collapsed={collapsed}
          onToggleCollapse={onToggleCollapse}
          userName={userName}
          unreadCount={unreadCount}
          darkMode={darkMode}
          onToggleTheme={onToggleTheme}
          onNotificationsClick={onNotificationsClick}
          onProfileClick={onProfileClick}
          onLogout={onLogout}
        />
        <Content style={{ padding: 24, minHeight: 'calc(100vh - 56px)', overflow: 'auto' }}>
          <div style={{ maxWidth: 1400, margin: '0 auto' }}>{children}</div>
        </Content>
      </Layout>
    </Layout>
  );
}
