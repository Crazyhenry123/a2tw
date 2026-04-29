/**
 * Phase 5.1c: dept-admin escalation inbox hooks.
 *
 * Two separate query keys so mutating an admin-resolve on a single
 * escalation invalidates both the admin queue AND the owner's inbox
 * (the row moves between both views at the same time).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult, UseQueryResult } from '@tanstack/react-query';
import { apiClient } from '../client';

export type EscalationStatus = 'open' | 'acknowledged' | 'resolved' | 'dismissed';

export type EscalationReason =
  | 'not_approved'
  | 'not_live_in_dept'
  | 'incomplete_definition'
  | 'dept_unknown'
  | 'user_submitted'
  | 'other';

export interface PackageEscalation {
  id: string;
  pkg_id: string;
  proposal_id: string;
  workspace_id: string;
  department: string | null;
  opened_by: string;
  opened_by_agent: boolean;
  reason: EscalationReason;
  summary: string;
  residual_findings: unknown[];
  suggested_action: string;
  status: EscalationStatus;
  resolved_by: string | null;
  resolved_at: string | null;
  resolution_note: string | null;
  created_at: string;
  updated_at: string;
}

/** Escalations the caller either opened or owns (via workspace). */
export function useMyEscalations(opts?: {
  statusFilter?: EscalationStatus;
}): UseQueryResult<PackageEscalation[], Error> {
  const sf = opts?.statusFilter;
  return useQuery({
    queryKey: ['package-escalations', 'mine', sf ?? 'all'],
    queryFn: () =>
      apiClient
        .get<PackageEscalation[]>('/api/v1/package-escalations/mine', {
          params: sf ? { status_filter: sf } : undefined,
        })
        .then((r) => r.data),
    staleTime: 5_000,
  });
}

/** Filter "my escalations" to those for a specific package — handy on
 *  the package-review page where we only care about one pkg_id.
 */
export function usePackageEscalationsForPkg(
  pkgId: string | undefined,
): UseQueryResult<PackageEscalation[], Error> {
  return useQuery({
    queryKey: ['package-escalations', 'pkg', pkgId],
    queryFn: async () => {
      const { data } = await apiClient.get<PackageEscalation[]>(
        '/api/v1/package-escalations/mine',
      );
      return data.filter((e) => e.pkg_id === pkgId);
    },
    enabled: !!pkgId,
    staleTime: 5_000,
  });
}

/** Admin queue (role_level <= 1). Dept admins see their dept by
 *  default; global admins can pass ``department`` to filter.
 */
export function useEscalationQueue(opts?: {
  statusFilter?: EscalationStatus;
  department?: string;
}): UseQueryResult<PackageEscalation[], Error> {
  return useQuery({
    queryKey: [
      'package-escalations',
      'queue',
      opts?.statusFilter ?? 'open',
      opts?.department ?? 'my-dept',
    ],
    queryFn: () =>
      apiClient
        .get<PackageEscalation[]>('/api/v1/package-escalations', {
          params: {
            status_filter: opts?.statusFilter ?? 'open',
            ...(opts?.department ? { department: opts.department } : {}),
          },
        })
        .then((r) => r.data),
    staleTime: 5_000,
  });
}

/** Admin resolves (or dismisses / acknowledges) an escalation. */
export function useResolveEscalation(): UseMutationResult<
  PackageEscalation,
  Error,
  {
    escalationId: string;
    status: Exclude<EscalationStatus, 'open'>;
    resolutionNote?: string;
  }
> {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ escalationId, status, resolutionNote }) =>
      apiClient
        .patch<PackageEscalation>(
          `/api/v1/package-escalations/${escalationId}/resolve`,
          { status, resolution_note: resolutionNote },
        )
        .then((r) => r.data),
    onSuccess: () => {
      // Both inboxes change in lockstep.
      qc.invalidateQueries({ queryKey: ['package-escalations'] });
    },
  });
}

/** User-submitted escalation (the "Escalate to admin" button on the
 *  package page when they give up). Agents post via the repair tool.
 */
export function useOpenEscalation(): UseMutationResult<
  { id: string; status: EscalationStatus; already_open: boolean },
  Error,
  {
    pkgId: string;
    proposalId: string;
    workspaceId: string;
    reason: EscalationReason;
    summary: string;
    residualFindings?: unknown[];
    suggestedAction?: string;
  }
> {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v) =>
      apiClient
        .post<{
          id: string;
          status: EscalationStatus;
          already_open: boolean;
        }>('/api/v1/package-escalations', {
          pkg_id: v.pkgId,
          proposal_id: v.proposalId,
          workspace_id: v.workspaceId,
          reason: v.reason,
          summary: v.summary,
          residual_findings: v.residualFindings ?? [],
          suggested_action: v.suggestedAction ?? '',
          opened_by_agent: false,
        })
        .then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['package-escalations'] });
    },
  });
}
