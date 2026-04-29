import {
  useQuery,
  useMutation,
  useQueryClient,
  type UseQueryResult,
  type UseMutationResult,
} from '@tanstack/react-query';
import { apiClient } from '../client';

// ── Types ──

export interface PackageManifestFile {
  path: string;
  checksum: string;
}

export interface SkillAuthorizationError {
  skill_ref: string;
  reason: string;
  hint?: string;
  agent_name?: string;
}

export interface PackageValidationFinding {
  path: string;
  line?: number;
  message: string;
  severity?: 'error' | 'warning';
}

export interface PackageManifest {
  pkg_id: string;
  proposal_id: string;
  workspace_id: string;
  schema_version: string;
  built_at: string;
  built_by?: string;
  content_hash: string;
  files: PackageManifestFile[];
  sources?: {
    skills?: Array<{ id: string; name?: string; version?: string | number }>;
    mcps?: Array<{ id: string; name?: string }>;
    guardrails?: Array<{ id: string; name?: string }>;
    policies?: Array<{ id: string; name?: string }>;
  };
  deployment_plan?: {
    agentcore_resources?: string[];
    estimated_cost_per_invocation_usd?: number;
    [k: string]: unknown;
  };
  // Findings surfaced by Phase 1 SkillResolver + Phase 4 CodeValidator.
  // Populated only when the build detected issues; absent on clean builds.
  skill_authorization_errors?: SkillAuthorizationError[];
  validation_errors?: PackageValidationFinding[];
}

export interface PackageSummary {
  pkg_id: string;
  workspace_id: string;
  proposal_id: string;
  s3_prefix: string | null;
  content_hash: string | null;
  status: 'built' | 'signed' | 'deployed' | string;
  built_at: string | null;
  signed_at: string | null;
  signed_by: string | null;
  deployment_id: string | null;
}

export interface PackageDetail extends PackageSummary {
  manifest: PackageManifest;
  signed_urls?: Record<string, string>;
}

export interface ValidationError {
  path: string;
  line?: number;
  message: string;
  severity: 'error' | 'warning';
}

export interface ValidationResult {
  pkg_id: string;
  ok: boolean;
  errors: ValidationError[];
}

// ── Hooks ──

// Cache key shapes:
//   ['packages', 'list', workspaceId]          — one list per workspace
//   ['packages', 'detail', pkgId]              — single package manifest
//   ['packages', 'file', pkgId, path]          — single file content
//   ['packages', pkgId]                        — legacy alias used nowhere
// Each mutation invalidates only the keys it affects, scoped by workspaceId
// or pkgId so that e.g. signing a package in workspace A does not trigger a
// refetch of package lists in workspace B.

export function usePackageList(
  workspaceId: string | undefined,
): UseQueryResult<PackageSummary[], Error> {
  return useQuery({
    queryKey: ['packages', 'list', workspaceId],
    queryFn: () =>
      apiClient
        .get<PackageSummary[]>('/api/v1/packages', { params: { workspace_id: workspaceId } })
        .then((r) => r.data),
    enabled: !!workspaceId,
  });
}

export function usePackage(
  pkgId: string | undefined,
): UseQueryResult<PackageDetail, Error> {
  return useQuery({
    queryKey: ['packages', 'detail', pkgId],
    queryFn: () =>
      apiClient.get<PackageDetail>(`/api/v1/packages/${pkgId}`).then((r) => r.data),
    enabled: !!pkgId,
  });
}

export function usePackageFile(
  pkgId: string | undefined,
  path: string | undefined,
): UseQueryResult<string, Error> {
  return useQuery({
    queryKey: ['packages', 'file', pkgId, path],
    queryFn: () =>
      apiClient
        .get<string>(`/api/v1/packages/${pkgId}/files/${path}`, {
          // Always treat as text; the caller decides what to do with binary.
          responseType: 'text',
          transformResponse: [(v) => v],
        })
        .then((r) => r.data),
    enabled: !!pkgId && !!path,
    // Files can be large; keep cached but don't refetch aggressively
    staleTime: 30_000,
  });
}

export function useUpdatePackageFile(): UseMutationResult<
  { path: string; checksum: string; bytes: number },
  Error,
  { pkgId: string; path: string; content: string }
> {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ pkgId, path, content }) =>
      apiClient
        .put<{ path: string; checksum: string; bytes: number }>(
          `/api/v1/packages/${pkgId}/files/${path}`,
          content,
          { headers: { 'Content-Type': _contentTypeForPath(path) } },
        )
        .then((r) => r.data),
    onSuccess: (_, vars) => {
      qc.invalidateQueries({ queryKey: ['packages', 'detail', vars.pkgId] });
      qc.invalidateQueries({ queryKey: ['packages', 'file', vars.pkgId, vars.path] });
    },
  });
}

export function useSignPackage(
  workspaceId: string | undefined,
): UseMutationResult<
  {
    pkg_id: string;
    status: string;
    signed_at: string;
    signed_by: string;
    content_hash: string;
  },
  Error,
  string
> {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (pkgId: string) =>
      apiClient
        .post<{
          pkg_id: string;
          status: string;
          signed_at: string;
          signed_by: string;
          content_hash: string;
        }>(`/api/v1/packages/${pkgId}/sign`)
        .then((r) => r.data),
    onSuccess: (_, pkgId) => {
      qc.invalidateQueries({ queryKey: ['packages', 'detail', pkgId] });
      if (workspaceId) {
        qc.invalidateQueries({ queryKey: ['packages', 'list', workspaceId] });
      }
    },
  });
}

export function useBuildPackage(
  workspaceId: string | undefined,
): UseMutationResult<
  { pkg_id: string; s3_prefix: string; manifest: PackageManifest },
  Error,
  string
> {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (proposalId: string) =>
      apiClient
        .post<{ pkg_id: string; s3_prefix: string; manifest: PackageManifest }>(
          '/api/v1/packages/build',
          { proposal_id: proposalId },
        )
        .then((r) => r.data),
    onSuccess: () => {
      if (workspaceId) {
        qc.invalidateQueries({ queryKey: ['packages', 'list', workspaceId] });
      }
    },
  });
}

// ── Phase 5.3/5.4: sandbox verification ──

export interface VerificationProbe {
  name: string;
  passed: boolean;
  exit_code: number;
  stdout: string;
  stderr: string;
  duration_ms: number;
}

export interface PackageVerification {
  pkg_id: string;
  passed: boolean;
  probes: VerificationProbe[];
  duration_ms: number;
  error: string | null;
  content_hash?: string;
}

export interface LatestVerification {
  exists: boolean;
  passed?: boolean;
  content_hash?: string;
  package_content_hash?: string;
  stale?: boolean;
  probes?: VerificationProbe[];
  duration_ms?: number;
  error?: string | null;
  verified_at?: string | null;
  verified_by?: string | null;
}

export function useLatestVerification(pkgId: string | undefined) {
  return useQuery({
    queryKey: ['packages', 'verify', pkgId],
    queryFn: () =>
      apiClient
        .get<LatestVerification>(`/api/v1/packages/${pkgId}/verify`)
        .then((r) => r.data),
    enabled: !!pkgId,
  });
}

export function useVerifyPackage(): UseMutationResult<PackageVerification, Error, string> {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (pkgId: string) =>
      apiClient
        .post<PackageVerification>(`/api/v1/packages/${pkgId}/verify`)
        .then((r) => r.data),
    onSuccess: (_, pkgId) => {
      qc.invalidateQueries({ queryKey: ['packages', 'verify', pkgId] });
    },
  });
}

export function useValidatePackage(): UseMutationResult<ValidationResult, Error, string> {
  return useMutation({
    mutationFn: (pkgId: string) =>
      apiClient
        .post<ValidationResult>(`/api/v1/packages/${pkgId}/validate`)
        .then((r) => r.data),
  });
}

// ── Repair jobs (Phase 5.2) ──

export type RepairJobStatus =
  | 'queued'
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'cancelled';

export interface RepairJobProgress {
  step?: string;
  iteration?: number;
  total?: number;
  resolver_count?: number;
  validator_count?: number;
  model?: string;
  usd_so_far?: number;
  [k: string]: unknown;
}

export interface RepairTranscriptEntry {
  step: string;
  [k: string]: unknown;
}

export interface RepairBudget {
  usd: number;
  cost_warning?: boolean;
  input_tokens?: number;
  output_tokens?: number;
  cache_read_tokens?: number;
  cache_write_tokens?: number;
}

export interface RepairOutcome {
  success: boolean;
  iterations: number;
  stopped_reason?: string;
  patches?: Array<Record<string, unknown>>;
  final_findings?: unknown[];
  ci_runs?: unknown[];
  escalations?: unknown[];
  budget_spent?: RepairBudget;
  transcript?: RepairTranscriptEntry[];
}

export interface RepairJob {
  id: string;
  package_id: string;
  proposal_id: string;
  status: RepairJobStatus;
  progress: RepairJobProgress;
  outcome: RepairOutcome | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export function useEnqueueRepairJob(): UseMutationResult<
  { repair_job_id: string; status: 'queued' },
  Error,
  string
> {
  return useMutation({
    mutationFn: (pkgId: string) =>
      apiClient
        .post<{ repair_job_id: string; status: 'queued' }>(
          `/api/v1/packages/${pkgId}/repair`,
        )
        .then((r) => r.data),
  });
}

// Polls the repair job while it's queued/running, then freezes at the
// terminal state. Callers flip ``enabled`` off once they've shown the
// final outcome (or leave it on; React Query skips refetch for terminal
// rows because ``refetchInterval`` returns ``false``).
export function useRepairJob(
  pkgId: string | undefined,
  repairJobId: string | undefined,
  opts?: { enabled?: boolean; intervalMs?: number },
): UseQueryResult<RepairJob, Error> {
  const intervalMs = opts?.intervalMs ?? 1500;
  return useQuery({
    queryKey: ['packages', 'repair', pkgId, repairJobId],
    queryFn: () =>
      apiClient
        .get<RepairJob>(`/api/v1/packages/${pkgId}/repair/${repairJobId}`)
        .then((r) => r.data),
    enabled: (opts?.enabled ?? true) && !!pkgId && !!repairJobId,
    refetchInterval: (q) => {
      const d = q.state.data as RepairJob | undefined;
      if (!d) return intervalMs;
      if (d.status === 'queued' || d.status === 'running') return intervalMs;
      return false;
    },
    // Don't use stale cached data for a new poll — always show the
    // latest server-side progress.
    staleTime: 0,
  });
}

// ── Utilities ──

function _contentTypeForPath(path: string): string {
  if (path.endsWith('.json')) return 'application/json';
  if (path.endsWith('.md')) return 'text/markdown';
  if (path.endsWith('.py')) return 'text/x-python';
  if (path.endsWith('.cedar')) return 'text/plain';
  return 'text/plain';
}

export function languageForPath(path: string): string {
  if (path.endsWith('.py')) return 'python';
  if (path.endsWith('.json')) return 'json';
  if (path.endsWith('.md')) return 'markdown';
  if (path.endsWith('.cedar')) return 'plaintext';
  if (path.endsWith('.zip')) return 'plaintext';
  return 'plaintext';
}

export function isBinaryPath(path: string): boolean {
  // Extensions the text editor (Monaco) cannot safely render. Anything listed
  // here is shown as "binary — download to view" in the UI.
  const lower = path.toLowerCase();
  return (
    lower.endsWith('.zip') ||
    lower.endsWith('.tar') ||
    lower.endsWith('.gz') ||
    lower.endsWith('.pdf') ||
    lower.endsWith('.png') ||
    lower.endsWith('.jpg') ||
    lower.endsWith('.jpeg') ||
    lower.endsWith('.gif') ||
    lower.endsWith('.webp') ||
    lower.endsWith('.wasm') ||
    lower.endsWith('.woff') ||
    lower.endsWith('.woff2') ||
    lower.endsWith('.ttf')
  );
}
