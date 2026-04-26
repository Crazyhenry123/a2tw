import React, { useMemo } from 'react';
import { ResourceMultiSelect } from '@a2tw/design-system';
import type { ResourceType, ResourceOption } from '@a2tw/design-system';
import {
  useSkills,
  useMCPServers,
  useDataSources,
  useGuardrails,
  useWorkspace,
} from '@a2tw/api-client';

interface Props {
  resource_type: ResourceType;
  workspace_id: string;
  value: string[];
  onChange: (next: string[]) => void;
  disabled?: boolean;
}

/**
 * Feature-level wrapper that hydrates the dumb design-system ResourceMultiSelect
 * with workspace-scoped options fetched via existing api-client hooks.
 */
export function WorkspaceResourcePicker({
  resource_type,
  workspace_id,
  value,
  onChange,
  disabled,
}: Props) {
  // Always call hooks unconditionally to satisfy rules-of-hooks
  const skills = useSkills();
  const mcps = useMCPServers({ limit: 200 });
  const dataSources = useDataSources({ limit: 200 });
  const guardrails = useGuardrails();
  const workspace = useWorkspace(workspace_id);

  const { options, isLoading } = useMemo<{
    options: ResourceOption[];
    isLoading: boolean;
  }>(() => {
    switch (resource_type) {
      case 'skill': {
        const items = skills.data?.items ?? [];
        return {
          options: items.map((s) => ({
            value: s.id,
            label: s.name,
            sublabel: s.category || s.skill_type,
          })),
          isLoading: skills.isLoading,
        };
      }
      case 'mcp': {
        const items = mcps.data?.servers ?? [];
        return {
          options: items.map((m) => ({
            value: m.id,
            label: m.display_name || m.name,
            sublabel: m.source_registry,
            tags: m.categories,
          })),
          isLoading: mcps.isLoading,
        };
      }
      case 'data_source': {
        const items = dataSources.data?.items ?? [];
        // Filter to workspace if bound; otherwise show all (admin convenience)
        const wsId = workspace_id;
        const filtered = wsId
          ? items.filter(
              (d) => d.workspace_ids?.includes(wsId) || (d.workspace_ids ?? []).length === 0
            )
          : items;
        return {
          options: filtered.map((d) => ({
            value: d.id,
            label: d.name,
            sublabel: d.source_type,
          })),
          isLoading: dataSources.isLoading,
        };
      }
      case 'kb': {
        // Workspace carries a list of bound KB ids; we don't have a KB catalog
        // hook yet — expose the ids as the options list so users can still
        // select them by id. Display uses the last 8 chars as a short handle.
        const kbIds = workspace.data?.knowledge_base_ids ?? [];
        return {
          options: kbIds.map((id) => ({
            value: id,
            label: id,
            sublabel: 'knowledge base',
          })),
          isLoading: workspace.isLoading,
        };
      }
      case 'guardrail': {
        const items = guardrails.data ?? [];
        return {
          options: items.map((g) => ({
            value: g.id,
            label: g.name,
            sublabel: g.is_mandatory ? 'mandatory' : g.scope_type,
          })),
          isLoading: guardrails.isLoading,
        };
      }
      default:
        return { options: [], isLoading: false };
    }
  }, [
    resource_type,
    workspace_id,
    skills.data,
    skills.isLoading,
    mcps.data,
    mcps.isLoading,
    dataSources.data,
    dataSources.isLoading,
    guardrails.data,
    guardrails.isLoading,
    workspace.data,
    workspace.isLoading,
  ]);

  return (
    <ResourceMultiSelect
      resource_type={resource_type}
      workspace_id={workspace_id}
      value={value}
      onChange={onChange}
      options={options}
      isLoading={isLoading}
      disabled={disabled}
    />
  );
}
