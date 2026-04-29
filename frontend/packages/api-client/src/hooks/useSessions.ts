import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

export interface GenerationSession {
  id: string;
  workspace_id: string;
  user_id: string;
  status: string;
  messages: { role: string; content: string; timestamp: string }[];
  proposal_id: string | null;
  created_at: string;
}

export interface Proposal {
  id: string;
  workspace_id: string;
  session_id: string;
  version: number;
  system_type: string;
  architecture: { agents: any[]; connections: any[] };
  orchestration_plan: Record<string, any>;
  resource_estimate: Record<string, any>;
  status: string;
  created_at: string;
  confirmed_at: string | null;
}

export function useWorkspaceSessions(workspaceId: string) {
  return useQuery({
    queryKey: ['sessions', 'workspace', workspaceId],
    queryFn: () =>
      apiClient.get<GenerationSession[]>('/api/v1/sessions', { params: { workspace_id: workspaceId } }).then((r) => r.data),
    enabled: !!workspaceId,
  });
}

export function useCreateSession() {
  return useMutation({
    mutationFn: (data: { workspace_id: string; initial_message: string }) =>
      apiClient.post<GenerationSession>('/api/v1/sessions', data).then((r) => r.data),
  });
}

export function useSession(id: string) {
  return useQuery({
    queryKey: ['sessions', id],
    queryFn: () => apiClient.get<GenerationSession>(`/api/v1/sessions/${id}`).then((r) => r.data),
    enabled: !!id,
  });
}

export function useSendMessage() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ sessionId, content }: { sessionId: string; content: string }) =>
      apiClient.post<GenerationSession>(`/api/v1/sessions/${sessionId}/message`, { content }).then((r) => r.data),
    onSuccess: (data) => qc.setQueryData(['sessions', data.id], data),
  });
}

export function useProposal(id: string) {
  return useQuery({
    queryKey: ['proposals', id],
    queryFn: () => apiClient.get<Proposal>(`/api/v1/proposals/${id}`).then((r) => r.data),
    enabled: !!id,
  });
}

// Summary shape — lighter than Proposal; the full payload loads on
// click via useProposal(id). Fields match the backend list endpoint.
export interface ProposalSummary {
  id: string;
  workspace_id: string;
  session_id: string;
  version: number;
  system_type: string | null;
  status: string;
  summary: string | null;
  created_at: string | null;
  confirmed_at: string | null;
}

export function useWorkspaceProposals(workspaceId: string | undefined) {
  return useQuery({
    queryKey: ['proposals', 'list', workspaceId],
    queryFn: () =>
      apiClient
        .get<ProposalSummary[]>('/api/v1/proposals', {
          params: { workspace_id: workspaceId },
        })
        .then((r) => r.data),
    enabled: !!workspaceId,
  });
}

export function useConfirmProposal() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (proposalId: string) =>
      apiClient.post<Proposal>(`/api/v1/proposals/${proposalId}/confirm`).then((r) => r.data),
    onSuccess: (data) => qc.setQueryData(['proposals', data.id], data),
  });
}

// ── Session Budget ──

export interface SessionBudget {
  token_budget: number;
  token_spent: number;
  budget_remaining: number;
  steps_taken: number;
  max_steps: number;
  status: string;
  budget_exceeded: boolean;
}

export function useSessionBudget(sessionId: string | undefined) {
  return useQuery({
    queryKey: ['session-budget', sessionId],
    queryFn: () => apiClient.get<SessionBudget>(`/api/v1/sessions/${sessionId}/budget`).then((r) => r.data),
    enabled: !!sessionId,
    refetchInterval: 10000,
  });
}

export function useExtendBudget() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ sessionId, additionalTokens }: { sessionId: string; additionalTokens: number }) =>
      apiClient.post(`/api/v1/sessions/${sessionId}/budget/extend`, { additional_tokens: additionalTokens }).then((r) => r.data),
    onSuccess: (_, vars) => qc.invalidateQueries({ queryKey: ['session-budget', vars.sessionId] }),
  });
}

// ── Expert Agent workspace context ──
// Powers the Studio sidebar: shows exactly the skills, MCPs, guardrails,
// data sources, KBs, and models the Expert Agent has available.

export interface AgentContextItem {
  id?: string;
  name?: string;
}

export interface AgentContextResponse {
  workspace_id: string;
  agents: Array<AgentContextItem & { role?: string; model?: string }>;
  mobs: Array<AgentContextItem & { topology_type?: string; target_task?: string; status?: string }>;
  bound_skills: AgentContextItem[];
  guardrails: Array<AgentContextItem & { scope_type?: string; is_mandatory?: boolean }>;
  data_sources: Array<AgentContextItem & { source_type?: string; description?: string }>;
  knowledge_bases: AgentContextItem[];
  mcp_servers: Array<AgentContextItem & { source?: string; mob_ids?: string[] }>;
  available_models: Array<{ model_id?: string; name?: string }>;
  aws_resources_count: number;
}

export function useAgentContext(workspaceId: string | undefined) {
  return useQuery({
    queryKey: ['agent-context', workspaceId],
    queryFn: () =>
      apiClient
        .get<AgentContextResponse>(`/api/v1/sessions/context/${workspaceId}`)
        .then((r) => r.data),
    enabled: !!workspaceId,
    staleTime: 30_000,
  });
}
