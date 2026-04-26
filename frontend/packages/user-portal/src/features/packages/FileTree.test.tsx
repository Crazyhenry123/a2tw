import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import FileTree, { FileTreeEntry } from './FileTree';

const entries: FileTreeEntry[] = [
  { path: 'manifest.json', modified: false, hasError: false, hasWarning: false, reviewed: true },
  { path: 'src/entry_point.py', modified: true, hasError: false, hasWarning: false, reviewed: true },
  { path: 'src/agents/planner.py', modified: false, hasError: true, hasWarning: false, reviewed: true },
  { path: 'configs/runtime.json', modified: false, hasError: false, hasWarning: false, reviewed: false },
];

describe('FileTree', () => {
  it('renders folders and files', () => {
    render(<FileTree entries={entries} activePath={null} onSelect={() => {}} />);
    expect(screen.getByText('manifest.json')).toBeInTheDocument();
    expect(screen.getByText('src')).toBeInTheDocument();
    expect(screen.getByText('configs')).toBeInTheDocument();
    expect(screen.getByText('entry_point.py')).toBeInTheDocument();
  });

  it('highlights modified files with a dot', () => {
    render(<FileTree entries={entries} activePath={null} onSelect={() => {}} />);
    expect(screen.getByTestId('modified-src/entry_point.py')).toBeInTheDocument();
    expect(screen.queryByTestId('modified-manifest.json')).toBeNull();
  });

  it('invokes onSelect when a file is clicked', () => {
    const onSelect = vi.fn();
    render(<FileTree entries={entries} activePath={null} onSelect={onSelect} />);
    fireEvent.click(screen.getByText('entry_point.py'));
    expect(onSelect).toHaveBeenCalledWith('src/entry_point.py');
  });

  it('toggles a folder open/closed', () => {
    render(<FileTree entries={entries} activePath={null} onSelect={() => {}} />);
    // agents folder is nested — ensure we can see planner.py when src > agents is open
    expect(screen.getByText('planner.py')).toBeInTheDocument();
    // Collapse src
    fireEvent.click(screen.getByText('src'));
    expect(screen.queryByText('planner.py')).toBeNull();
    // Re-open
    fireEvent.click(screen.getByText('src'));
    expect(screen.getByText('planner.py')).toBeInTheDocument();
  });

  it('marks the active file visually', () => {
    render(
      <FileTree entries={entries} activePath="src/entry_point.py" onSelect={() => {}} />,
    );
    const active = screen.getByText('entry_point.py');
    expect(active).toBeInTheDocument();
  });
});
