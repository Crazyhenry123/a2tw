import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface CostSummary {
  period: string;
  total_cost_usd: number;
  by_model: Record<string, number>;
  budget_status: string;
}

export interface Budget {
  id: string;
  scope: string;
  monthly_limit_usd: number;
  current_spend: number;
  created_at: string;
}

export function useCostSummary() {
  return useQuery({
    queryKey: ['cost', 'summary'],
    queryFn: () => apiClient.get<CostSummary>('/api/v1/cost/summary').then((r) => r.data),
  });
}

export function useBudgets() {
  return useQuery({
    queryKey: ['cost', 'budgets'],
    queryFn: () => apiClient.get<Budget[]>('/api/v1/cost/budgets').then((r) => r.data),
  });
}

export function useCreateBudget() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { scope: string; monthly_limit_usd: number }) =>
      apiClient.post<Budget>('/api/v1/cost/budgets', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['cost', 'budgets'] }),
  });
}
