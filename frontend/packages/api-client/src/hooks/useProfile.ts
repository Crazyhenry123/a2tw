import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface UserProfile {
  id: string;
  email: string;
  display_name: string;
  department: string;
  department_id: string | null;
  job_title: string;
  role_id: string;
  role_name: string;
  role_level: number;
  permissions: string[];
  status: string;
  created_at: string;
  updated_at: string;
}

export function useProfile() {
  return useQuery({
    queryKey: ['profile'],
    queryFn: () => apiClient.get<UserProfile>('/api/v1/profile').then((r) => r.data),
  });
}

export function useUpdateProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: Partial<Pick<UserProfile, 'display_name'>>) =>
      apiClient.patch<UserProfile>('/api/v1/profile', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['profile'] }),
  });
}
