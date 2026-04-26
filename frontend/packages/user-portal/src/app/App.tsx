import React, { useEffect } from 'react';
import { BrowserRouter } from 'react-router-dom';
import { ConfigProvider, message } from 'antd';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { lightTheme, darkTheme } from '@a2tw/design-system';
import { useAppStore } from './store';
import { AppRoutes } from './routes';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

export function App() {
  const darkMode = useAppStore((s) => s.darkMode);

  useEffect(() => {
    const onForbidden = (e: Event) => {
      const detail = (e as CustomEvent).detail;
      message.error(detail || 'Access denied');
    };
    const onQuotaExceeded = (e: Event) => {
      const detail = (e as CustomEvent).detail;
      message.warning(detail || 'Quota exceeded');
    };
    window.addEventListener('a2tw:forbidden', onForbidden);
    window.addEventListener('a2tw:quota-exceeded', onQuotaExceeded);
    return () => {
      window.removeEventListener('a2tw:forbidden', onForbidden);
      window.removeEventListener('a2tw:quota-exceeded', onQuotaExceeded);
    };
  }, []);

  return (
    <QueryClientProvider client={queryClient}>
      <ConfigProvider theme={darkMode ? darkTheme : lightTheme}>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </ConfigProvider>
    </QueryClientProvider>
  );
}
