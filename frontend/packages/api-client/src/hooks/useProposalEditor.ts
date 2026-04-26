import axios from 'axios';
import {
  useQuery,
  useMutation,
  useQueryClient,
  type UseQueryResult,
  type UseMutationResult,
} from '@tanstack/react-query';
import { apiClient } from '../client';

// ── ProposalV2 types ──

export interface AgentBindingV2 {
  name: string;
  role: 'supervisor' | 'executor' | 'pipeline_stage' | 'specialist';
  system_prompt: string;
  model_id: string;
  skills: string[];
  mcp_servers: string[];
  knowledge_bases: string[];
  data_sources: string[];
  guardrails: string[];
  memory_config: { scope?: 'session' | 'long_term'; ttl_days?: number } & Record<string, any>;
  tools: string[];
}

export interface TopologyConfigV2 {
  type: 'single' | 'supervisor_executor' | 'serial_pipeline' | 'swarm' | 'graph';
  entry_agent: string;
  connections: Array<{ from: string; to: string; condition?: string }>;
}

export interface RuntimeConfigV2 {
  timeout_seconds: number;
  max_concurrent_sessions: number;
  network_mode: 'PUBLIC' | 'VPC';
  environment_variables: Record<string, string>;
  // Optional: IAM role ARN the deployed system will assume. Unset → default
  // platform role (workspace-scoped via session tags).
  runtime_role_arn?: string | null;
}

export interface ProposalV2 {
  schema_version: 'v2';
  id: string;
  workspace_id: string;
  session_id: string;
  version: number;
  system_type: string;
  description: string;
  agents: AgentBindingV2[];
  topology: TopologyConfigV2;
  runtime_config: RuntimeConfigV2;
  policies: string[];
  resource_estimate: Record<string, any>;
  status:
    | 'draft'
    | 'editing'
    | 'confirmed'
    | 'packaging'
    | 'packaged'
    | 'signed'
    | 'deploying'
    | 'deployed';
}

// The backend stores V2 body inside the `architecture` JSONB on the proposal row
export interface ProposalV2Envelope {
  id: string;
  workspace_id: string;
  session_id: string;
  version: number;
  system_type: string;
  status: ProposalV2['status'];
  created_at?: string;
  confirmed_at?: string | null;
  resource_estimate?: Record<string, any>;
  architecture: ProposalV2 | Record<string, any>;
  // legacy fields may be present
  orchestration_plan?: Record<string, any>;
}

export interface ScanFinding {
  severity: 'info' | 'warn' | 'critical';
  code: string;
  message: string;
  path: string;
}

// ── Hooks ──

// Single source of truth for proposal-v2 cache keys. Mutations invalidate
// exactly this key; any divergence between the query and the invalidation
// key leaves the cache stale after a save / confirm.
export const proposalV2QueryKey = (proposalId: string) => ['proposal-v2', proposalId];

export function useProposalV2(
  proposalId: string | undefined,
): UseQueryResult<ProposalV2Envelope, Error> {
  return useQuery({
    queryKey: proposalV2QueryKey(proposalId || ''),
    queryFn: () =>
      apiClient.get<ProposalV2Envelope>(`/api/v1/proposals/${proposalId}`).then((r) => r.data),
    enabled: !!proposalId,
  });
}

export function useUpdateProposalV2(): UseMutationResult<
  ProposalV2Envelope,
  Error,
  { proposalId: string; body: ProposalV2 }
> {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ proposalId, body }) =>
      apiClient.put<ProposalV2Envelope>(`/api/v1/proposals/${proposalId}`, body).then((r) => r.data),
    onSuccess: (data) => {
      qc.setQueryData(proposalV2QueryKey(data.id), data);
      qc.invalidateQueries({ queryKey: proposalV2QueryKey(data.id) });
    },
  });
}

interface ScanResponse {
  proposal_id: string;
  has_critical: boolean;
  findings: ScanFinding[];
}

export function useScanProposalV2(): UseMutationResult<ScanFinding[], Error, string> {
  return useMutation({
    mutationFn: (proposalId: string) =>
      apiClient
        .post<ScanResponse | ScanFinding[]>(`/api/v1/proposals/${proposalId}/scan`)
        .then((r) => {
          const body = r.data as any;
          // Backend returns { proposal_id, has_critical, findings } — unwrap.
          // Tolerate a bare array for future/legacy compatibility.
          if (Array.isArray(body)) return body as ScanFinding[];
          return Array.isArray(body?.findings) ? (body.findings as ScanFinding[]) : [];
        }),
  });
}

export interface ConfirmError {
  findings?: ScanFinding[];
  detail?: string;
}

export function useConfirmProposalV2(): UseMutationResult<
  ProposalV2Envelope,
  { status: number; data: ConfirmError },
  { proposalId: string; force?: boolean }
> {
  const qc = useQueryClient();
  return useMutation<
    ProposalV2Envelope,
    { status: number; data: ConfirmError },
    { proposalId: string; force?: boolean }
  >({
    mutationFn: async ({ proposalId, force }) => {
      try {
        const r = await apiClient.post<ProposalV2Envelope>(
          `/api/v1/proposals/${proposalId}/confirm`,
          null,
          { params: force ? { force: true } : undefined }
        );
        return r.data;
      } catch (e: unknown) {
        if (axios.isAxiosError(e)) {
          throw {
            status: e.response?.status ?? 500,
            data: (e.response?.data as ConfirmError) ?? {},
          };
        }
        throw { status: 500, data: {} as ConfirmError };
      }
    },
    onSuccess: (data) => {
      qc.setQueryData(proposalV2QueryKey(data.id), data);
      qc.invalidateQueries({ queryKey: proposalV2QueryKey(data.id) });
    },
  });
}

// Utility: derive ProposalV2 from the envelope (defensively)
export function extractV2(envelope: ProposalV2Envelope | undefined): ProposalV2 | null {
  if (!envelope) return null;
  const arch = envelope.architecture as any;
  if (arch?.schema_version === 'v2') {
    // Fill in top-level fields from envelope when missing on architecture
    return {
      schema_version: 'v2',
      id: arch.id ?? envelope.id,
      workspace_id: arch.workspace_id ?? envelope.workspace_id,
      session_id: arch.session_id ?? envelope.session_id,
      version: arch.version ?? envelope.version,
      system_type: arch.system_type ?? envelope.system_type,
      description: arch.description ?? '',
      agents: arch.agents ?? [],
      topology:
        arch.topology ?? {
          type: 'single',
          entry_agent: arch.agents?.[0]?.name ?? '',
          connections: [],
        },
      runtime_config:
        arch.runtime_config ?? {
          timeout_seconds: 300,
          max_concurrent_sessions: 10,
          network_mode: 'PUBLIC',
          environment_variables: {},
        },
      policies: arch.policies ?? [],
      resource_estimate: arch.resource_estimate ?? envelope.resource_estimate ?? {},
      status: arch.status ?? envelope.status,
    };
  }
  // Legacy V1 — best effort adapter so the editor still renders
  return {
    schema_version: 'v2',
    id: envelope.id,
    workspace_id: envelope.workspace_id,
    session_id: envelope.session_id,
    version: envelope.version,
    system_type: envelope.system_type,
    description: '',
    agents: (arch?.agents ?? []).map((a: any) => ({
      name: a.name ?? 'agent',
      role: a.role ?? 'specialist',
      system_prompt: a.system_prompt ?? '',
      model_id: a.model_id ?? 'anthropic.claude-sonnet-4-20250514-v1:0',
      skills: a.skills ?? [],
      mcp_servers: a.mcp_servers ?? [],
      knowledge_bases: a.knowledge_bases ?? [],
      data_sources: a.data_sources ?? [],
      guardrails: a.guardrails ?? [],
      memory_config: a.memory_config ?? {},
      tools: a.tools ?? [],
    })),
    topology: {
      type: (arch?.pattern as any) ?? 'single',
      entry_agent: arch?.agents?.[0]?.name ?? '',
      connections: arch?.connections ?? [],
    },
    runtime_config: {
      timeout_seconds: 300,
      max_concurrent_sessions: 10,
      network_mode: 'PUBLIC',
      environment_variables: {},
    },
    policies: arch?.policies ?? [],
    resource_estimate: envelope.resource_estimate ?? {},
    status: envelope.status,
  };
}

// Simple JSONPath-like matcher:
//   Supports $.agents[0].skills, $.topology.type, agents[0].skills
export function matchPath(findingPath: string, fieldPath: string): boolean {
  const norm = (p: string) => p.replace(/^\$\.?/, '').replace(/^\./, '');
  return norm(findingPath) === norm(fieldPath);
}
