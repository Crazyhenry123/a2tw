import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { setAuthUserId } from '@a2tw/api-client';

interface AdminUser {
  user_id: string;
  email: string;
  display_name: string;
  department: string;
  role: string;
  role_level: number;
}

interface AdminState {
  user: AdminUser | null;
  darkMode: boolean;
  sidebarCollapsed: boolean;
  setUser: (user: AdminUser | null) => void;
  toggleDarkMode: () => void;
  toggleSidebar: () => void;
  logout: () => void;
}

export const useAdminStore = create<AdminState>()(
  persist(
    (set) => ({
      user: null,
      darkMode: false,
      sidebarCollapsed: false,
      setUser: (user) => {
        setAuthUserId(user?.user_id ?? null);
        set({ user });
      },
      toggleDarkMode: () => set((s) => ({ darkMode: !s.darkMode })),
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      logout: () => {
        setAuthUserId(null);
        set({ user: null });
      },
    }),
    { name: 'a2tw-admin-state' }
  )
);

const stored = useAdminStore.getState().user;
if (stored) setAuthUserId(stored.user_id);
