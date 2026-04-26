import React from 'react';
import { BrowserRouter } from 'react-router-dom';
import { ConfigProvider } from 'antd';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { lightTheme, darkTheme } from '@a2tw/design-system';
import { useAdminStore } from './store';
import { AdminRoutes } from './routes';

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: false } },
});

export function App() {
  const darkMode = useAdminStore((s) => s.darkMode);
  return (
    <QueryClientProvider client={queryClient}>
      <ConfigProvider theme={darkMode ? darkTheme : lightTheme}>
        <BrowserRouter>
          <AdminRoutes />
        </BrowserRouter>
      </ConfigProvider>
    </QueryClientProvider>
  );
}
