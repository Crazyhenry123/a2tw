import axios from 'axios';

// Default to same-origin so production builds hit the CloudFront edge
// that also serves the SPA. Override with VITE_API_BASE_URL for local dev
// when the Vite dev server is on a different origin than the API.
const BASE_URL = import.meta.env.VITE_API_BASE_URL || '';

export const apiClient = axios.create({
  baseURL: BASE_URL,
  timeout: 15000,
  headers: { 'Content-Type': 'application/json' },
});

let _userId: string | null = null;

export function setAuthUserId(userId: string | null) {
  _userId = userId;
}

export function getAuthUserId(): string | null {
  return _userId;
}

export function getBaseUrl(): string {
  return BASE_URL;
}

apiClient.interceptors.request.use((config) => {
  if (_userId) {
    config.headers['X-Dev-User-Id'] = _userId;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status;
    const detail = error.response?.data?.detail;

    if (status === 401) {
      window.location.href = '/login';
    } else if (status === 403) {
      // Dispatch a custom event so UI layers can show a notification
      window.dispatchEvent(
        new CustomEvent('a2tw:forbidden', { detail: detail || 'Access denied' }),
      );
    } else if (status === 429) {
      window.dispatchEvent(
        new CustomEvent('a2tw:quota-exceeded', { detail: detail || 'Quota exceeded' }),
      );
    }

    return Promise.reject(error);
  }
);
