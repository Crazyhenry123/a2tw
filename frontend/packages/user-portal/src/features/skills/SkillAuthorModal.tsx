/**
 * Phase 6: SKILL.md authoring modal.
 *
 * Split-pane editor:
 *   - Left: Monaco editor for raw SKILL.md
 *   - Right: live preview of parsed frontmatter + body
 *
 * Validation is debounced (~400ms) against
 * ``POST /api/v1/skills/validate-frontmatter``. Create is disabled
 * until the validator returns ok=true. This is the only authoring
 * surface for MD-based skills — raw JSON API calls will still work
 * but the create/update endpoints now re-validate server-side so
 * they can't bypass the frontmatter gate.
 *
 * The MIN_DESCRIPTION_LEN=20 rule + allowed-keys=[name,description]
 * are enforced server-side; this component surfaces the server's
 * error text verbatim so the user sees the exact hint.
 */
import React, { useEffect, useMemo, useState } from 'react';
import {
  Alert, Button, Input, Modal, Select, Space, Tag, Typography, message,
} from 'antd';
import { CheckCircleOutlined, CloseCircleOutlined, FileMarkdownOutlined } from '@ant-design/icons';
import Editor, { loader } from '@monaco-editor/react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '@a2tw/api-client';

const { Text, Paragraph } = Typography;

try {
  loader.config({
    paths: { vs: 'https://cdn.jsdelivr.net/npm/monaco-editor@0.52.0/min/vs' },
  });
} catch {
  // already configured
}

const DEFAULT_TEMPLATE = `---
name: my_skill
description: One-sentence description (at least 20 characters). This is what models see.
---
# My Skill

Describe when to invoke this skill and what it produces. Keep the body focused — the frontmatter name + description is what the model reads at tool-selection time.

## When to use

- Condition 1
- Condition 2

## Invocation

\`use_my_skill(...)\`
`;

interface ValidateResponse {
  ok: boolean;
  name?: string;
  description?: string;
  body_preview?: string;
  error?: string;
}

interface SkillAuthorModalProps {
  open: boolean;
  onClose: () => void;
  /** Called once the POST succeeds so the parent can refetch its list. */
  onCreated?: (skillId: string) => void;
}

export default function SkillAuthorModal({
  open, onClose, onCreated,
}: SkillAuthorModalProps) {
  const [skillMd, setSkillMd] = useState(DEFAULT_TEMPLATE);
  const [category, setCategory] = useState('general');
  const [validation, setValidation] = useState<ValidateResponse | null>(null);
  const queryClient = useQueryClient();

  // Debounced validation — don't hammer the backend as the user types.
  useEffect(() => {
    if (!open) return;
    const handle = setTimeout(async () => {
      try {
        const { data } = await apiClient.post<ValidateResponse>(
          '/api/v1/skills/validate-frontmatter',
          { skill_md: skillMd },
        );
        setValidation(data);
      } catch (err: any) {
        // Network failure shouldn't clobber a previously-valid state
        // — only surface as "validator unavailable" if the user hits
        // Create; it'll fail cleanly on the server-side parse.
        setValidation({ ok: false, error: 'Validator unavailable. Create will re-validate server-side.' });
      }
    }, 400);
    return () => clearTimeout(handle);
  }, [skillMd, open]);

  // Reset state when the modal opens fresh.
  useEffect(() => {
    if (open) {
      setSkillMd(DEFAULT_TEMPLATE);
      setCategory('general');
      setValidation(null);
    }
  }, [open]);

  const createMutation = useMutation({
    mutationFn: () =>
      apiClient
        .post<{ id: string }>('/api/v1/skills', {
          // The server derives name + description from the parsed
          // frontmatter; we still send a top-level name to satisfy the
          // existing SkillCreate schema (min_length=1) — the router
          // overwrites description from the parsed frontmatter.
          name: validation?.name ?? 'new_skill',
          category,
          skill_type: 'composite',
          skill_md: skillMd,
        })
        .then((r) => r.data),
    onSuccess: (data) => {
      message.success(`Skill "${validation?.name}" created as draft.`);
      queryClient.invalidateQueries({ queryKey: ['dept', 'skills'] });
      queryClient.invalidateQueries({ queryKey: ['skills'] });
      onCreated?.(data.id);
      onClose();
    },
    onError: (err: any) => {
      const detail = err?.response?.data?.detail;
      if (typeof detail === 'object' && detail?.message) {
        message.error(detail.message);
      } else {
        message.error(typeof detail === 'string' ? detail : 'Failed to create skill');
      }
    },
  });

  const canCreate = useMemo(
    () => !!validation?.ok && !createMutation.isPending,
    [validation, createMutation.isPending],
  );

  return (
    <Modal
      open={open}
      onCancel={onClose}
      width={1100}
      title={
        <Space>
          <FileMarkdownOutlined />
          <span>Author new skill (SKILL.md)</span>
        </Space>
      }
      footer={[
        <Button key="cancel" onClick={onClose}>Cancel</Button>,
        <Button
          key="create"
          type="primary"
          onClick={() => createMutation.mutate()}
          disabled={!canCreate}
          loading={createMutation.isPending}
        >
          Create as draft
        </Button>,
      ]}
    >
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message={
          <Text style={{ fontSize: 12 }}>
            The frontmatter (<Text code>name</Text> + <Text code>description</Text>)
            is what the model reads when deciding whether to invoke this skill.
            Keep <Text code>description</Text> clear and {' '}
            <Text strong>at least 20 characters</Text>. The body is the skill's
            full instructions — shown to the model only after it picks the tool.
          </Text>
        }
      />

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
        <div>
          <div style={{ marginBottom: 6, display: 'flex', alignItems: 'center', gap: 8 }}>
            <Text strong style={{ fontSize: 12 }}>SKILL.md</Text>
            {validation && (
              <Tag
                color={validation.ok ? 'success' : 'error'}
                icon={validation.ok ? <CheckCircleOutlined /> : <CloseCircleOutlined />}
                style={{ fontSize: 11 }}
              >
                {validation.ok ? 'valid' : 'invalid'}
              </Tag>
            )}
          </div>
          <div
            style={{
              border: '1px solid var(--ant-color-border)',
              borderRadius: 4,
              height: 420,
              overflow: 'hidden',
            }}
          >
            <Editor
              height="100%"
              language="markdown"
              theme="vs-light"
              value={skillMd}
              onChange={(v) => setSkillMd(v ?? '')}
              options={{
                minimap: { enabled: false },
                lineNumbers: 'on',
                wordWrap: 'on',
                fontSize: 12,
              }}
            />
          </div>
          {!validation?.ok && validation?.error && (
            <Alert
              type="error"
              showIcon
              style={{ marginTop: 8 }}
              message={<Text style={{ fontSize: 12 }}>{validation.error}</Text>}
            />
          )}
        </div>

        <div>
          <div style={{ marginBottom: 6 }}>
            <Text strong style={{ fontSize: 12 }}>Preview</Text>
          </div>
          <div
            style={{
              border: '1px solid var(--ant-color-border)',
              borderRadius: 4,
              padding: 12,
              height: 420,
              overflowY: 'auto',
              background: 'var(--ant-color-fill-quaternary)',
            }}
          >
            {validation?.ok ? (
              <>
                <Paragraph style={{ marginBottom: 4 }}>
                  <Text strong>name:</Text> <Text code>{validation.name}</Text>
                </Paragraph>
                <Paragraph style={{ marginBottom: 12 }}>
                  <Text strong>description:</Text> {validation.description}
                </Paragraph>
                <Text type="secondary" style={{ fontSize: 11 }}>
                  The model sees the tool as{' '}
                  <Text code>use_{validation.name}</Text>.
                </Text>
                <hr style={{ margin: '12px 0', border: 'none', borderTop: '1px solid var(--ant-color-border)' }} />
                <Text strong style={{ fontSize: 12 }}>Body preview:</Text>
                <pre
                  style={{
                    marginTop: 6,
                    fontSize: 12,
                    whiteSpace: 'pre-wrap',
                    fontFamily: 'inherit',
                  }}
                >
                  {validation.body_preview}
                </pre>
              </>
            ) : (
              <Text type="secondary" style={{ fontSize: 12 }}>
                Preview appears once the frontmatter parses.
              </Text>
            )}
          </div>

          <div style={{ marginTop: 10 }}>
            <Text strong style={{ fontSize: 12, display: 'block', marginBottom: 4 }}>
              Category
            </Text>
            <Select
              value={category}
              onChange={setCategory}
              style={{ width: '100%' }}
              size="small"
              options={[
                { value: 'general', label: 'general' },
                { value: 'communication', label: 'communication' },
                { value: 'data', label: 'data' },
                { value: 'development', label: 'development' },
                { value: 'integration', label: 'integration' },
                { value: 'productivity', label: 'productivity' },
              ]}
            />
          </div>
        </div>
      </div>
    </Modal>
  );
}
