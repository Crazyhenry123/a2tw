import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ResourceMultiSelect } from '../ResourceMultiSelect';

const options = [
  { value: 'skill-1', label: 'csv_parser', sublabel: 'data' },
  { value: 'skill-2', label: 'pdf_extractor', sublabel: 'data' },
  { value: 'skill-3', label: 'slack_poster', sublabel: 'integration' },
];

describe('ResourceMultiSelect', () => {
  it('renders with selected values as tags', () => {
    const onChange = vi.fn();
    render(
      <ResourceMultiSelect
        resource_type="skill"
        workspace_id="ws-1"
        value={['skill-1']}
        onChange={onChange}
        options={options}
      />
    );
    // Selected tag should render with its label
    expect(screen.getByTestId('selected-skill-skill-1')).toBeInTheDocument();
    expect(screen.getByTestId('resource-multiselect-skill')).toHaveAttribute('data-workspace', 'ws-1');
  });

  it('filters options by search text and selects one', async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(
      <ResourceMultiSelect
        resource_type="skill"
        workspace_id="ws-1"
        value={[]}
        onChange={onChange}
        options={options}
      />
    );

    // Open the combobox
    const input = screen.getByRole('combobox');
    await user.click(input);
    await user.type(input, 'pdf');

    // Click the filtered option
    const pdf = await screen.findByText(/pdf_extractor/);
    await user.click(pdf);

    expect(onChange).toHaveBeenCalled();
    const last = onChange.mock.calls[onChange.mock.calls.length - 1][0];
    expect(last).toContain('skill-2');
  });

  it('removes a selected option via tag close', async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(
      <ResourceMultiSelect
        resource_type="mcp"
        workspace_id="ws-1"
        value={['skill-1', 'skill-2']}
        onChange={onChange}
        options={options}
      />
    );
    // Antd renders a close icon inside the tag
    const tag = screen.getByTestId('selected-mcp-skill-1');
    const closeBtn = tag.querySelector('.ant-tag-close-icon') as HTMLElement;
    expect(closeBtn).toBeTruthy();
    fireEvent.click(closeBtn);
    expect(onChange).toHaveBeenCalled();
    const last = onChange.mock.calls[onChange.mock.calls.length - 1][0];
    expect(last).not.toContain('skill-1');
    expect(last).toContain('skill-2');
  });
});
