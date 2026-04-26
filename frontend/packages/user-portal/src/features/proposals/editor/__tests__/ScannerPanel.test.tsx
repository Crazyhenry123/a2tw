import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { ScannerPanel } from '../ScannerPanel';
import type { ScanFinding } from '@a2tw/api-client';

const findings: ScanFinding[] = [
  { severity: 'critical', code: 'NO_ENTRY', message: 'Entry agent not set', path: 'topology.entry_agent' },
  { severity: 'warn', code: 'EMPTY_PROMPT', message: 'Agent has empty system prompt', path: 'agents[0].system_prompt' },
  { severity: 'warn', code: 'NO_SKILLS', message: 'Agent has no skills', path: 'agents[0].skills' },
  { severity: 'info', code: 'HINT', message: 'Consider adding a guardrail', path: 'agents[0].guardrails' },
];

describe('ScannerPanel', () => {
  it('renders findings grouped by severity', () => {
    render(
      <ScannerPanel findings={findings} onRescan={() => {}} onJumpToPath={() => {}} />
    );
    // Groups render
    expect(screen.getByTestId('scanner-group-critical')).toBeInTheDocument();
    expect(screen.getByTestId('scanner-group-warn')).toBeInTheDocument();
    expect(screen.getByTestId('scanner-group-info')).toBeInTheDocument();
    // Counts: 1 critical, 2 warn, 1 info
    const rows = screen.getAllByTestId('scanner-finding');
    expect(rows.length).toBe(4);
  });

  it('shows empty state when no findings', () => {
    render(<ScannerPanel findings={[]} onRescan={() => {}} />);
    expect(screen.getByText(/No findings/i)).toBeInTheDocument();
  });

  it('fires onJumpToPath when a path link is clicked', () => {
    const onJump = vi.fn();
    render(<ScannerPanel findings={findings} onRescan={() => {}} onJumpToPath={onJump} />);
    const links = screen.getAllByTestId('scanner-path-link');
    fireEvent.click(links[0]);
    expect(onJump).toHaveBeenCalled();
    expect(onJump.mock.calls[0][0]).toMatch(/topology\.entry_agent|agents\[0\]/);
  });

  it('fires onRescan when the rescan button is clicked', () => {
    const onRescan = vi.fn();
    render(<ScannerPanel findings={findings} onRescan={onRescan} />);
    fireEvent.click(screen.getByTestId('scanner-rescan'));
    expect(onRescan).toHaveBeenCalledOnce();
  });
});
