import React from 'react';
import { Outlet, useNavigate, useLocation } from 'react-router-dom';
import { AppShell } from '@a2tw/design-system';
import { useUnreadCount } from '@a2tw/api-client';
import { useAppStore } from './store';

export function MainLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, darkMode, sidebarCollapsed, toggleDarkMode, toggleSidebar, logout } = useAppStore();
  const { data: unreadData } = useUnreadCount();

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  return (
    <AppShell
      collapsed={sidebarCollapsed}
      onToggleCollapse={toggleSidebar}
      selectedKey={`/${location.pathname.split('/')[1]}`}
      onNavigate={(key) => navigate(key)}
      userName={user?.display_name || 'User'}
      unreadCount={unreadData?.unread_count ?? 0}
      darkMode={darkMode}
      onToggleTheme={toggleDarkMode}
      onNotificationsClick={() => navigate('/notifications')}
      onProfileClick={() => navigate('/profile')}
      onLogout={handleLogout}
    >
      <Outlet />
    </AppShell>
  );
}
