import React, { useCallback, useMemo, useState } from 'react';
import { Alert, Button, Space } from 'antd';
import Editor from '@monaco-editor/react';
import type { ProposalV2 } from '@a2tw/api-client';

interface Props {
  value: ProposalV2;
  onApply: (next: ProposalV2) => void;
  height?: number | string;
}

/**
 * Minimal, Zod-free runtime validator. The full ProposalV2 shape is defined in
 * types, but we only block on structural issues that would break the form.
 */
function validateProposalV2(parsed: unknown): { ok: true; value: ProposalV2 } | { ok: false; errors: string[] } {
  const errors: string[] = [];
  if (!parsed || typeof parsed !== 'object') {
    return { ok: false, errors: ['Root must be a JSON object'] };
  }
  const p = parsed as any;
  if (p.schema_version !== 'v2') errors.push('schema_version must be "v2"');
  if (typeof p.id !== 'string') errors.push('id must be a string');
  if (typeof p.workspace_id !== 'string') errors.push('workspace_id must be a string');
  if (!Array.isArray(p.agents)) errors.push('agents must be an array');
  else {
    p.agents.forEach((a: any, i: number) => {
      if (!a || typeof a !== 'object') errors.push(`agents[${i}] must be an object`);
      else {
        if (typeof a.name !== 'string') errors.push(`agents[${i}].name must be a string`);
        if (!['supervisor', 'executor', 'pipeline_stage', 'specialist'].includes(a.role))
          errors.push(`agents[${i}].role must be one of supervisor|executor|pipeline_stage|specialist`);
      }
    });
  }
  if (!p.topology || typeof p.topology !== 'object') errors.push('topology must be an object');
  else {
    if (!['single', 'supervisor_executor', 'serial_pipeline', 'swarm', 'graph'].includes(p.topology.type))
      errors.push('topology.type must be one of single|supervisor_executor|serial_pipeline|swarm|graph');
    if (!Array.isArray(p.topology.connections))
      errors.push('topology.connections must be an array');
  }
  if (!p.runtime_config || typeof p.runtime_config !== 'object')
    errors.push('runtime_config must be an object');
  return errors.length ? { ok: false, errors } : { ok: true, value: p as ProposalV2 };
}

export function AdvancedJsonTab({ value, onApply, height = 540 }: Props) {
  // Keep the editor's text as local state so typing never snaps back to a
  // re-serialized form value mid-edit. Sync on value.id or version change.
  const initial = useMemo(() => JSON.stringify(value, null, 2), [value]);
  const [text, setText] = useState(initial);
  const [errors, setErrors] = useState<string[]>([]);
  const [dirty, setDirty] = useState(false);

  // Reset when proposal id or version changes (new proposal loaded)
  React.useEffect(() => {
    setText(JSON.stringify(value, null, 2));
    setErrors([]);
    setDirty(false);
  }, [value.id, value.version]);

  const handleChange = useCallback((next: string | undefined) => {
    setText(next ?? '');
    setDirty(true);
  }, []);

  const handleApply = () => {
    let parsed: unknown;
    try {
      parsed = JSON.parse(text);
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : 'parse error';
      setErrors([`JSON parse error: ${msg}`]);
      return;
    }
    const result = validateProposalV2(parsed);
    if (!result.ok) {
      setErrors(result.errors);
      return;
    }
    setErrors([]);
    setDirty(false);
    onApply(result.value);
  };

  const handleReset = () => {
    setText(JSON.stringify(value, null, 2));
    setErrors([]);
    setDirty(false);
  };

  return (
    <div data-testid="advanced-json-tab">
      <Space style={{ marginBottom: 8 }}>
        <Button type="primary" onClick={handleApply} disabled={!dirty} data-testid="json-apply">
          Apply to form
        </Button>
        <Button onClick={handleReset} disabled={!dirty} data-testid="json-reset">
          Reset
        </Button>
      </Space>
      {errors.length > 0 && (
        <Alert
          type="error"
          showIcon
          message="Validation errors"
          description={
            <ul style={{ margin: 0, paddingLeft: 20 }}>
              {errors.map((e, i) => (
                <li key={i}>{e}</li>
              ))}
            </ul>
          }
          style={{ marginBottom: 8 }}
        />
      )}
      <div style={{ border: '1px solid var(--ant-color-border)', borderRadius: 6, overflow: 'hidden' }}>
        <Editor
          height={height}
          language="json"
          value={text}
          onChange={handleChange}
          options={{
            minimap: { enabled: false },
            scrollBeyondLastLine: false,
            fontSize: 13,
            lineNumbers: 'on',
            folding: true,
            formatOnPaste: true,
          }}
        />
      </div>
    </div>
  );
}

export default AdvancedJsonTab;
