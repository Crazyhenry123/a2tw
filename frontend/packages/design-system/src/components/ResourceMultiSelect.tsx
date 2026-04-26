import React, { useMemo } from 'react';
import { Select, Spin, Tag } from 'antd';
import type { SelectProps } from 'antd';

export type ResourceType =
  | 'skill'
  | 'mcp'
  | 'kb'
  | 'data_source'
  | 'guardrail';

export interface ResourceOption {
  value: string;
  label: string;
  sublabel?: string;
  tags?: string[];
}

export interface ResourceMultiSelectProps {
  resource_type: ResourceType;
  workspace_id: string;
  value: string[];
  onChange: (next: string[]) => void;
  // Data injected by the feature layer. The design-system component stays
  // dumb so it has no runtime dep on api-client. The feature layer passes
  // filtered options, isLoading, and an optional noun label.
  options: ResourceOption[];
  isLoading?: boolean;
  placeholder?: string;
  disabled?: boolean;
  size?: SelectProps['size'];
  // Optional: controls whether to show sublabel in dropdown
  showSublabel?: boolean;
}

const RESOURCE_LABELS: Record<ResourceType, string> = {
  skill: 'skills',
  mcp: 'MCP servers',
  kb: 'knowledge bases',
  data_source: 'data sources',
  guardrail: 'guardrails',
};

/**
 * Searchable, multi-select combobox for workspace-scoped resources.
 *
 * The component is presentation-only: the feature layer is expected to fetch
 * options via useSkills / useMCPServers / useKnowledgeBases / useDataSources /
 * useGuardrails (scoped to `workspace_id`) and pass them in as `options`.
 * This keeps the design-system package free of `@a2tw/api-client` coupling.
 */
export function ResourceMultiSelect({
  resource_type,
  workspace_id: _workspace_id, // used by the caller's hook, stored for test inspection
  value,
  onChange,
  options,
  isLoading,
  placeholder,
  disabled,
  size,
  showSublabel = true,
}: ResourceMultiSelectProps) {
  // Build the Select options list. Use useMemo so ref equality is stable.
  const selectOptions = useMemo(() => {
    return options.map((opt) => ({
      value: opt.value,
      label: showSublabel && opt.sublabel ? `${opt.label} — ${opt.sublabel}` : opt.label,
      title: opt.sublabel,
    }));
  }, [options, showSublabel]);

  const nounLabel = RESOURCE_LABELS[resource_type];

  return (
    <Select
      mode="multiple"
      value={value}
      onChange={(next) => onChange(next as string[])}
      options={selectOptions}
      placeholder={placeholder ?? `Select ${nounLabel}`}
      disabled={disabled}
      size={size}
      allowClear
      showSearch
      optionFilterProp="label"
      style={{ width: '100%' }}
      notFoundContent={isLoading ? <Spin size="small" /> : 'No results'}
      maxTagCount="responsive"
      data-testid={`resource-multiselect-${resource_type}`}
      data-workspace={_workspace_id}
      tagRender={(props) => {
        const { label, value: v, closable, onClose } = props;
        return (
          <Tag
            closable={closable}
            onClose={onClose}
            style={{ marginInlineEnd: 4 }}
            data-testid={`selected-${resource_type}-${v}`}
          >
            {label}
          </Tag>
        );
      }}
    />
  );
}
