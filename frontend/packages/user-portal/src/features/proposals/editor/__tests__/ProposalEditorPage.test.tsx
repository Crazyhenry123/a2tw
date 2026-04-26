import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ProposalV2Envelope, ScanFinding } from '@a2tw/api-client';

// ── Mocks ──
// Monaco has no jsdom support; render a simple textarea stand-in.
vi.mock('@monaco-editor/react', () => ({
  default: ({ value, onChange }: any) => (
    <textarea
      data-testid="monaco-mock"
      value={value}
      onChange={(e) => onChange?.(e.target.value)}
    />
  ),
}));

const mockEnvelope: ProposalV2Envelope = {
  id: 'prop-1',
  workspace_id: 'ws-1',
  session_id: 'sess-1',
  version: 1,
  system_type: 'supervisor_executor',
  status: 'draft',
  resource_estimate: { monthly_cost_usd: 1.23 },
  architecture: {
    schema_version: 'v2',
    id: 'prop-1',
    workspace_id: 'ws-1',
    session_id: 'sess-1',
    version: 1,
    system_type: 'supervisor_executor',
    description: 'Test proposal',
    status: 'draft',
    agents: [
      {
        name: 'supervisor_agent',
        role: 'supervisor',
        system_prompt: 'You coordinate.',
        model_id: 'anthropic.claude-sonnet-4-5-v2:0',
        skills: [],
        mcp_servers: [],
        knowledge_bases: [],
        data_sources: [],
        guardrails: [],
        memory_config: { scope: 'session', ttl_days: 0 },
        tools: [],
      },
      {
        name: 'executor_agent',
        role: 'executor',
        system_prompt: 'You execute.',
        model_id: 'anthropic.claude-haiku-4-5-v1:0',
        skills: [],
        mcp_servers: [],
        knowledge_bases: [],
        data_sources: [],
        guardrails: [],
        memory_config: { scope: 'session', ttl_days: 0 },
        tools: [],
      },
    ],
    topology: {
      type: 'supervisor_executor',
      entry_agent: 'supervisor_agent',
      connections: [{ from: 'supervisor_agent', to: 'executor_agent' }],
    },
    runtime_config: {
      timeout_seconds: 300,
      max_concurrent_sessions: 10,
      network_mode: 'PUBLIC',
      environment_variables: {},
    },
    policies: [],
    resource_estimate: {},
  } as any,
};

const scanFindings: ScanFinding[] = [
  { severity: 'warn', code: 'NO_SKILLS', message: 'No skills bound', path: 'agents[0].skills' },
];

const updateMutate = vi.fn(async () => mockEnvelope);
const scanMutate = vi.fn(async () => scanFindings);
const confirmMutate = vi.fn(async () => mockEnvelope);

vi.mock('@a2tw/api-client', async () => {
  const actual = await vi.importActual<any>('@a2tw/api-client');
  return {
    ...actual,
    useProposalV2: () => ({ data: mockEnvelope, isLoading: false, error: null }),
    useUpdateProposalV2: () => ({
      mutateAsync: updateMutate,
      isPending: false,
    }),
    useScanProposalV2: () => ({
      mutateAsync: scanMutate,
      isPending: false,
    }),
    useConfirmProposalV2: () => ({
      mutateAsync: confirmMutate,
      isPending: false,
    }),
    useSkills: () => ({ data: { items: [], total: 0 }, isLoading: false }),
    useMCPServers: () => ({ data: { servers: [], total: 0 }, isLoading: false }),
    useDataSources: () => ({ data: { items: [], total: 0 }, isLoading: false }),
    useGuardrails: () => ({ data: [], isLoading: false }),
    useWorkspace: () => ({
      data: { id: 'ws-1', name: 'Test WS', knowledge_base_ids: [] },
      isLoading: false,
    }),
  };
});

import { ProposalEditorPage } from '../ProposalEditorPage';

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[`/workspaces/ws-1/proposals/prop-1/edit`]}>
        <Routes>
          <Route
            path="/workspaces/:workspaceId/proposals/:proposalId/edit"
            element={<ProposalEditorPage />}
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

beforeEach(() => {
  updateMutate.mockClear();
  scanMutate.mockClear();
  confirmMutate.mockClear();
});

describe('ProposalEditorPage', () => {
  it('loads the proposal and shows agent names', async () => {
    renderPage();
    // description renders
    expect(await screen.findByTestId('editor-description')).toHaveTextContent('Test proposal');
    // both agents render in the form
    expect(await screen.findByDisplayValue('supervisor_agent')).toBeInTheDocument();
    expect(await screen.findByDisplayValue('executor_agent')).toBeInTheDocument();
  });

  it('runs the scanner on mount', async () => {
    renderPage();
    await waitFor(() => expect(scanMutate).toHaveBeenCalledWith('prop-1'));
  });

  it('saves on manual save click', async () => {
    const user = userEvent.setup();
    renderPage();
    const saveBtn = await screen.findByTestId('editor-save');
    await user.click(saveBtn);
    await waitFor(() =>
      expect(updateMutate).toHaveBeenCalledWith(
        expect.objectContaining({ proposalId: 'prop-1' })
      )
    );
  });
});
