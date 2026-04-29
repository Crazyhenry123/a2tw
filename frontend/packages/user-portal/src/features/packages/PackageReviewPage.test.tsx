import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

// ── Mock @monaco-editor/react so we don't spin up real Monaco in jsdom ──
vi.mock('@monaco-editor/react', () => ({
  __esModule: true,
  default: ({ value, onChange, options }: any) => (
    <textarea
      data-testid="monaco-editor"
      value={value ?? ''}
      readOnly={!!options?.readOnly}
      onChange={(e) => onChange?.(e.target.value)}
    />
  ),
  loader: { config: () => {} },
}));

// ── Mock diff viewer — it doesn't matter how it renders for these tests ──
vi.mock('react-diff-viewer-continued', () => ({
  __esModule: true,
  default: () => <div data-testid="diff-viewer" />,
}));

// ── Mock the api-client hooks & apiClient ──
const mockPackage = {
  pkg_id: 'pkg-abc1234567',
  workspace_id: 'ws-11111111',
  proposal_id: 'pr-22222222',
  s3_prefix: 'packages/pkg-abc1234567',
  content_hash: 'sha256:deadbeef',
  status: 'built' as const,
  built_at: '2026-04-17T00:00:00Z',
  signed_at: null,
  signed_by: null,
  deployment_id: null,
  manifest: {
    pkg_id: 'pkg-abc1234567',
    workspace_id: 'ws-11111111',
    proposal_id: 'pr-22222222',
    schema_version: 'v2',
    built_at: '2026-04-17T00:00:00Z',
    content_hash: 'sha256:deadbeef',
    files: [
      { path: 'manifest.json', checksum: 'sha256:aaa' },
      { path: 'src/entry_point.py', checksum: 'sha256:bbb' },
      { path: 'configs/runtime.json', checksum: 'sha256:ccc' },
    ],
    sources: { skills: [], mcps: [], guardrails: [], policies: [] },
    deployment_plan: {
      agentcore_resources: ['runtime', 'gateway'],
      estimated_cost_per_invocation_usd: 0.042,
    },
  },
};

const updateMutation = { mutateAsync: vi.fn().mockResolvedValue({ path: '', checksum: 'sha256:x', bytes: 10 }), isPending: false };
const signMutation = { mutateAsync: vi.fn().mockResolvedValue({ pkg_id: 'pkg-abc1234567', status: 'signed', content_hash: 'sha256:newhash', signed_at: '2026-04-17T01:00:00Z', signed_by: 'u1' }), isPending: false };
const validateMutation = { mutateAsync: vi.fn().mockResolvedValue({ pkg_id: 'pkg-abc1234567', ok: true, errors: [] }), isPending: false };
const buildMutation = { mutateAsync: vi.fn(), isPending: false };

vi.mock('@a2tw/api-client', () => ({
  usePackage: () => ({ data: mockPackage, isLoading: false, refetch: vi.fn() }),
  usePackageFile: (_pkgId: any, path: any) => ({
    data: path === 'configs/runtime.json' ? '{"agent":"test"}' : 'print("hello")',
    isLoading: false,
  }),
  useUpdatePackageFile: () => updateMutation,
  useSignPackage: () => signMutation,
  useValidatePackage: () => validateMutation,
  useBuildPackage: () => buildMutation,
  usePackageList: () => ({ data: [], isLoading: false }),
  // Phase 5.2b repair hooks — card renders nothing for this clean manifest.
  useEnqueueRepairJob: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useRepairJob: () => ({ data: undefined, isLoading: false }),
  // Phase 5.1c escalation hooks — empty list by default.
  usePackageEscalationsForPkg: () => ({ data: [], isLoading: false }),
  useOpenEscalation: () => ({ mutateAsync: vi.fn(), isPending: false }),
  // Eval button — moved to PackageReviewPage; stub so existing tests
  // keep mounting. No test exercises the button today.
  useRunEvaluation: () => ({ mutateAsync: vi.fn(), isPending: false }),
  // Phase 5.4 verification gate. Default stub returns a passing
  // verification so existing render/edit tests don't trip the
  // Sign Off gate.
  useVerifyPackage: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useLatestVerification: () => ({
    data: {
      exists: true,
      passed: true,
      stale: false,
      probes: [],
      duration_ms: 0,
    },
    isLoading: false,
  }),
  languageForPath: (p: string) => p.endsWith('.py') ? 'python' : 'json',
  isBinaryPath: (p: string) => p.endsWith('.zip'),
  apiClient: {
    get: vi.fn().mockResolvedValue({ data: [] }),
    post: vi.fn().mockResolvedValue({ data: { id: 'dep-1' } }),
  },
}));

// Mock design-system components to minimal stubs.
vi.mock('@a2tw/design-system', () => ({
  PageHeader: ({ title, extra, subtitle }: any) => (
    <div>
      <h1>{title}</h1>
      <div>{subtitle}</div>
      <div>{extra}</div>
    </div>
  ),
  StatusBadge: ({ status }: any) => <span>{status}</span>,
}));

import PackageReviewPage from './PackageReviewPage';

function renderPage(path = '/workspaces/ws-11111111/packages/pkg-abc1234567') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/workspaces/:wid/packages/:pkgId" element={<PackageReviewPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('PackageReviewPage', () => {
  beforeEach(() => {
    updateMutation.mutateAsync.mockClear();
    signMutation.mutateAsync.mockClear();
    validateMutation.mutateAsync.mockClear();
  });

  it('renders the file tree from the manifest', async () => {
    renderPage();
    await waitFor(() => {
      expect(screen.getByText('manifest.json')).toBeInTheDocument();
    });
    expect(screen.getByText('entry_point.py')).toBeInTheDocument();
    expect(screen.getByText('runtime.json')).toBeInTheDocument();
  });

  it('loads the first file into the Monaco editor', async () => {
    renderPage();
    await waitFor(() => {
      expect(screen.getByTestId('monaco-editor')).toBeInTheDocument();
    });
    const editor = screen.getByTestId('monaco-editor') as HTMLTextAreaElement;
    // First non-binary file should be manifest.json → we gave it the py fallback,
    // but the mock returns 'print("hello")' for non-runtime.json paths.
    expect(editor.value).toMatch(/print|agent/);
  });

  it('edits content and saves', async () => {
    renderPage();
    await waitFor(() => {
      expect(screen.getByTestId('monaco-editor')).toBeInTheDocument();
    });
    const editor = screen.getByTestId('monaco-editor') as HTMLTextAreaElement;
    fireEvent.change(editor, { target: { value: 'print("edited")' } });
    expect(editor.value).toBe('print("edited")');

    const saveBtn = screen.getByRole('button', { name: /Save/i });
    fireEvent.click(saveBtn);

    await waitFor(() => {
      expect(updateMutation.mutateAsync).toHaveBeenCalledWith(
        expect.objectContaining({ pkgId: 'pkg-abc1234567', content: 'print("edited")' }),
      );
    });
  });

  it('runs Scan and shows validation results', async () => {
    renderPage();
    await waitFor(() => expect(screen.getByTestId('monaco-editor')).toBeInTheDocument());
    const scanBtn = screen.getByRole('button', { name: /Scan/i });
    fireEvent.click(scanBtn);
    await waitFor(() => {
      expect(validateMutation.mutateAsync).toHaveBeenCalledWith('pkg-abc1234567');
    });
  });
});


// ── _readableBuildError ────────────────────────────────────────────
//
// Blank-page regression: FastAPI's 422 for skill-auth failures returns
// detail as {message, errors, validation_errors}, not a string. Passing
// the object to Ant Design's message.error / an error Alert crashed
// React with "Objects are not valid as a React child".

import { _readableBuildError } from './PackageReviewPage';
import axios, { AxiosError, AxiosHeaders } from 'axios';

function _mockAxiosError(data: unknown): AxiosError {
  const err = new Error('Request failed') as AxiosError;
  err.isAxiosError = true;
  err.config = { headers: new AxiosHeaders() } as any;
  err.toJSON = () => ({});
  err.response = {
    status: 422,
    statusText: 'Unprocessable Entity',
    headers: {},
    config: err.config,
    data,
  } as any;
  return err;
}

describe('_readableBuildError', () => {
  it('handles plain string detail', () => {
    const err = _mockAxiosError({ detail: 'Proposal not found' });
    expect(_readableBuildError(err)).toBe('Proposal not found');
  });

  it('handles structured 422 with message field', () => {
    const err = _mockAxiosError({
      detail: {
        message: 'Package build failed: 5 skill authorization error(s)',
        errors: [{ skill_ref: 'pdf' }, { skill_ref: 'docx' }],
        validation_errors: [],
      },
    });
    expect(_readableBuildError(err)).toBe(
      'Package build failed: 5 skill authorization error(s)',
    );
  });

  it('synthesizes a message when none is present on the detail object', () => {
    const err = _mockAxiosError({
      detail: {
        errors: [{ skill_ref: 'pdf' }, { skill_ref: 'docx' }],
        validation_errors: [{ path: 'src/x.py' }],
      },
    });
    const msg = _readableBuildError(err);
    expect(msg).toMatch(/2 skill authorization/i);
    expect(msg).toMatch(/1 validation/i);
  });

  it('falls back to err.message when no response body', () => {
    const err = new Error('Network Error') as AxiosError;
    err.isAxiosError = true;
    err.config = { headers: new AxiosHeaders() } as any;
    err.toJSON = () => ({});
    expect(_readableBuildError(err)).toBe('Network Error');
  });

  it('returns a generic string for non-axios errors', () => {
    expect(_readableBuildError(new Error('boom'))).toBe('Could not build package');
    expect(_readableBuildError('string-thrown')).toBe('Could not build package');
    expect(_readableBuildError(null)).toBe('Could not build package');
  });
});
