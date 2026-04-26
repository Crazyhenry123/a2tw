import { useMutation } from '@tanstack/react-query';
import { apiClient } from '../client';

interface LoginRequest {
  email: string;
  password: string;
}

interface LoginResponse {
  user_id: string;
  email: string;
  display_name: string;
  department: string;
  job_title: string;
  role: string;
  role_level: number;
  message: string;
}

export function useLogin() {
  return useMutation({
    mutationFn: async (data: LoginRequest): Promise<LoginResponse> => {
      // Dev mode: use dev-login endpoint (password not verified, email is the lookup key)
      const res = await apiClient.post<LoginResponse>('/api/v1/auth/dev-login', {
        email: data.email,
        display_name: '',
        department: '',
        job_title: '',
      });
      return res.data;
    },
  });
}
