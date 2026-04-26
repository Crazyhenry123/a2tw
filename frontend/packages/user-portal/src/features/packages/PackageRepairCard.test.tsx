import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

// Stub antd's message so the card's side-effectful calls don't error
// on render (it's the global instance, not bound to the Provider).
vi.mock('antd', async () => {
  const actual = await vi.importActual<typeof import('antd')>('antd');
  return {
    ...actual,
    message: {
      info: vi.fn(),
      success: vi.fn(),
      warning: vi.fn(),
      error: vi.fn(),
    },
  };
});

// Shared mock state the hook stubs read from.
const state: {
  enqueueImpl: ((pkgId: string) => Promise<{ repair_job_id: string; status: 'queued' }>) | null;
  jobData: any;
  jobIsLoading: boolean;
} = {
  enqueueImpl: null,
  jobData: undefined,
  jobIsLoading: false,
};

vi.mock('@a2tw/api-client', () => ({
  useEnqueueRepairJob: () => ({
    mutateAsync: (pkgId: string) => state.enqueueImpl!(pkgId),
    isPending: false,
  }),
  useRepairJob: (_pkgId: string | undefined, _jobId: string | undefined, opts: any) => ({
    data: (opts?.enabled ?? true) ? state.jobData : undefined,
    isLoading: state.jobIsLoading,
  }),
}));

import PackageRepairCard from './PackageRepairCard';
import type { PackageManifest } from '@a2tw/api-client';

function wrap(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

const cleanManifest: PackageManifest = {
  pkg_id: 'pkg-1',
  proposal_id: 'pr-1',
  workspace_id: 'ws-1',
  schema_version: 'v2',
  built_at: '2026-04-26T00:00:00Z',
  content_hash: 'sha256:deadbeef',
  files: [],
};

const manifestWithFindings: PackageManifest = {
  ...cleanManifest,
  skill_authorization_errors: [
    { skill_ref: 'pdf', reason: 'not_uuid', hint: 'Use Tool Studio', agent_name: 'writer' },
  ],
  validation_errors: [
    { path: 'src/entry_point.py', line: 7, message: 'SyntaxError', severity: 'error' },
  ],
};

describe('PackageRepairCard', () => {
  beforeEach(() => {
    state.enqueueImpl = null;
    state.jobData = undefined;
    state.jobIsLoading = false;
  });

  it('renders nothing for a clean manifest with no active job', () => {
    const { container } = wrap(
      <PackageRepairCard pkgId="pkg-1" manifest={cleanManifest} />,
    );
    expect(container.firstChild).toBeNull();
  });

  it('lists findings and shows the repair CTA when findings exist', () => {
    wrap(<PackageRepairCard pkgId="pkg-1" manifest={manifestWithFindings} />);
    expect(screen.getByText(/2 finding/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /ask expert to fix/i })).toBeInTheDocument();
  });

  it('transitions to progress view after enqueue succeeds', async () => {
    state.enqueueImpl = vi.fn(async () => ({
      repair_job_id: 'job-xyz',
      status: 'queued' as const,
    }));
    state.jobData = {
      id: 'job-xyz',
      package_id: 'pkg-1',
      proposal_id: 'pr-1',
      status: 'running',
      progress: {
        step: 'iteration_end',
        iteration: 1,
        total: 2,
        model: 'us.anthropic.claude-sonnet-4-6',
      },
      outcome: null,
      created_at: '2026-04-26T00:00:00Z',
      started_at: '2026-04-26T00:00:01Z',
      finished_at: null,
    };

    wrap(<PackageRepairCard pkgId="pkg-1" manifest={manifestWithFindings} />);
    fireEvent.click(screen.getByRole('button', { name: /ask expert to fix/i }));

    await waitFor(() => {
      expect(state.enqueueImpl).toHaveBeenCalledWith('pkg-1');
    });
    await waitFor(() => {
      expect(screen.getByText(/Expert agent is working/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/iteration 1/i)).toBeInTheDocument();
    // Model tag strips the ``us.anthropic.`` prefix.
    expect(screen.getByText('claude-sonnet-4-6')).toBeInTheDocument();
  });

  it('shows the terminal summary when the job completes', async () => {
    state.enqueueImpl = vi.fn(async () => ({
      repair_job_id: 'job-done',
      status: 'queued' as const,
    }));
    state.jobData = {
      id: 'job-done',
      package_id: 'pkg-1',
      proposal_id: 'pr-1',
      status: 'succeeded',
      progress: { step: 'all_resolved' },
      outcome: {
        success: true,
        iterations: 2,
        stopped_reason: 'all findings resolved',
        budget_spent: { usd: 0.12 },
        final_findings: [],
        transcript: [
          { step: 'start' },
          { step: 'iteration_end' },
          { step: 'all_resolved' },
        ],
      },
      created_at: '2026-04-26T00:00:00Z',
      started_at: '2026-04-26T00:00:01Z',
      finished_at: '2026-04-26T00:02:00Z',
    };

    wrap(<PackageRepairCard pkgId="pkg-1" manifest={manifestWithFindings} />);
    fireEvent.click(screen.getByRole('button', { name: /ask expert to fix/i }));

    await waitFor(() => {
      expect(screen.getByText(/Repair succeeded/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/2 iteration\(s\) · \$0\.120/)).toBeInTheDocument();
  });
});
