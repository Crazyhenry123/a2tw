import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { setAuthUserId } from '@a2tw/api-client';

interface AuthUser {
  user_id: string;
  email: string;
  display_name: string;
  department: string;
  job_title: string;
  role: string;
  role_level: number;
}

interface AppState {
  user: AuthUser | null;
  darkMode: boolean;
  sidebarCollapsed: boolean;
  setUser: (user: AuthUser | null) => void;
  toggleDarkMode: () => void;
  toggleSidebar: () => void;
  logout: () => void;
}

export const useAppStore = create<AppState>()(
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
    { name: 'a2tw-app-state' }
  )
);

// Restore auth header on app load
const stored = useAppStore.getState().user;
if (stored) {
  setAuthUserId(stored.user_id);
}
