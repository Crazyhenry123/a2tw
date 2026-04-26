import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface Skill {
  id: string;
  name: string;
  description: string;
  category: string;
  skill_type: string;
  source: string;
  status: string;
  owner_id: string;
  created_at: string;
}

export function useSkills(params?: { offset?: number; limit?: number }) {
  return useQuery({
    queryKey: ['skills', params],
    queryFn: () => apiClient.get<{ items: Skill[]; total: number }>('/api/v1/skills', { params }).then((r) => r.data),
  });
}

export function useSkillMarketplace(params?: { category?: string; query?: string }) {
  return useQuery({
    queryKey: ['skills-marketplace', params],
    queryFn: () =>
      apiClient.get<{ items: Skill[]; total: number }>('/api/v1/skills/marketplace', { params }).then((r) => r.data),
  });
}

export function useCreateSkill() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: Partial<Skill> & { definition?: any; input_schema?: any; output_schema?: any }) =>
      apiClient.post<Skill>('/api/v1/skills', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['skills'] }),
  });
}
