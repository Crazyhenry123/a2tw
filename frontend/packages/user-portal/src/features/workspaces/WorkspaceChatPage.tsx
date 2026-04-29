import React, { useEffect, useMemo, useState } from 'react';
import { useParams } from 'react-router-dom';
import {
  Alert,
  Badge,
  Button,
  Empty,
  Input,
  Modal,
  Space,
  Spin,
  Switch,
  Tag,
  Typography,
  message as antMessage,
} from 'antd';
import { DeleteOutlined, SendOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { apiClient, useDeployments, type Deployment } from '@a2tw/api-client';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import axios from 'axios';
import { useDeploymentChat } from './useDeploymentChat';

const { Text, Paragraph } = Typography;

const STATUS_COLOR: Record<string, string> = {
  deployed: '#22C55E',
  active: '#22C55E',
  failed: '#EF4444',
  pending: '#F59E0B',
  running: '#F59E0B',
  in_progress: '#F59E0B',
};

// Statuses where the runtime is actually invocable. Anything in-progress,
// failed, or stopped shouldn't appear in the chat selector — trying to
// stream against it would just 4xx/5xx.
const CHAT_READY_STATUSES = new Set(['deployed', 'active']);

export default function WorkspaceChatPage(): React.ReactElement {
  // Route param matches the rest of the user-portal workspace routes
  // (see `src/app/routes.tsx` — `:workspaceId`). An earlier draft of
  // this file used `:id`, which left `workspaceId` undefined at
  // runtime and silently filtered every deployment out of the list.
  const { workspaceId = '' } = useParams<{ workspaceId: string }>();
  const queryClient = useQueryClient();

  // "Include deleted" is opt-in. Soft-deleted deployments are hidden
  // by default (backend filters them). Flipping the Switch re-queries
  // with `?include_deleted=true` and widens the selector so the deleted
  // rows are actually visible (they'd otherwise fail the chat-ready
  // filter and be invisible anyway).
  const [includeDeleted, setIncludeDeleted] = useState(false);

  useEffect(() => {
    setIncludeDeleted(false);
  }, [workspaceId]);

  // Reuse the shared `useDeployments` hook rather than duplicating the
  // `/api/v1/deployments` query key. That way `invalidateQueries` from
  // the delete mutation + any other page invalidations stay coherent.
  const { data: allDeployments, isLoading } = useDeployments({ includeDeleted });

  const chatCandidates = useMemo<Deployment[]>(
    () =>
      (allDeployments ?? []).filter((d) => {
        if (d.workspace_id !== workspaceId) return false;
        // When the toggle is on, show everything in this workspace
        // (including deleted + non-chat-ready statuses) so the user can
        // see/triage what was removed. The deleted rows are visually
        // demoted + the delete button hidden below.
        if (includeDeleted) return true;
        return CHAT_READY_STATUSES.has(d.status);
      }),
    [allDeployments, workspaceId, includeDeleted],
  );

  const [selectedId, setSelectedId] = useState<string | undefined>(undefined);

  useEffect(() => {
    // Auto-select the first chat-ready deployment on mount / when the
    // list loads. Keep user's explicit pick if it's still in the list
    // and still invocable (not soft-deleted). When `includeDeleted` is
    // on, the candidate list contains rows we'd never want to
    // auto-select into the chat pane (deleted, failed, pending), so
    // narrow to a live row here.
    const liveCandidates = chatCandidates.filter(
      (d) => !d.deleted_at && CHAT_READY_STATUSES.has(d.status),
    );
    if (selectedId && liveCandidates.some((d) => d.id === selectedId)) return;
    if (liveCandidates.length > 0) {
      setSelectedId(liveCandidates[0].id);
    } else {
      setSelectedId(undefined);
    }
  }, [chatCandidates, selectedId]);

  // The hook requires a stable string; pass a placeholder when nothing
  // is selected so we don't re-create the hook on every render.
  const { messages, send, clear, isStreaming, sessionId, error } = useDeploymentChat(
    selectedId ?? 'none',
  );
  const [draft, setDraft] = useState('');

  const deleteMutation = useMutation({
    mutationFn: (id: string) =>
      apiClient
        .delete<{ deleted: boolean; warnings: string[] }>(`/api/v1/deployments/${id}`)
        .then((r) => r.data),
    onSuccess: (data, id) => {
      if (data.warnings && data.warnings.length > 0) {
        antMessage.warning(`Deleted with warnings: ${data.warnings.join('; ')}`);
      } else {
        antMessage.success('Deployment deleted');
      }
      // Match the key used by `useDeployments`.
      queryClient.invalidateQueries({ queryKey: ['deployments'] });
      if (selectedId === id) setSelectedId(undefined);
    },
    onError: (e: unknown) => {
      const detail = axios.isAxiosError(e)
        ? (e.response?.data?.detail ?? e.message)
        : (e instanceof Error ? e.message : 'Delete failed');
      antMessage.error(`Delete failed: ${detail}`);
    },
  });

  const handleSend = async () => {
    if (!selectedId || !draft.trim()) return;
    const toSend = draft;
    setDraft('');
    await send(toSend);
  };

  const handleDelete = (dep: Deployment) => {
    Modal.confirm({
      title: 'Delete deployment?',
      content: `Runtime, bundle, and package artifacts for ${dep.id} will be torn down. This cannot be undone.`,
      okText: 'Delete',
      okType: 'danger',
      onOk: () => deleteMutation.mutate(dep.id),
    });
  };

  const selected = chatCandidates.find((d) => d.id === selectedId);

  return (
    <div>
      <PageHeader
        title="Chat"
        subtitle="Send messages to any deployed agent in this workspace"
      />

      {isLoading ? (
        <Spin size="large" style={{ display: 'block', margin: '64px auto' }} />
      ) : chatCandidates.length === 0 ? (
        <>
          <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 8 }}>
            <Space size={6}>
              <Text type="secondary" style={{ fontSize: 12 }}>Include deleted</Text>
              <Switch
                size="small"
                checked={includeDeleted}
                onChange={setIncludeDeleted}
                checkedChildren="on"
                unCheckedChildren="off"
              />
            </Space>
          </div>
          <Empty
            description={
              includeDeleted
                ? 'No deployments in this workspace (including deleted).'
                : 'No deployed agents in this workspace yet. Deploy a proposal to start chatting.'
            }
          />
        </>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: '280px 1fr 260px', gap: 16 }}>
          {/* Left: deployment selector */}
          <div
            style={{
              background: '#fff',
              borderRadius: 6,
              padding: 12,
              border: '1px solid #f0f0f0',
            }}
          >
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                marginBottom: 8,
              }}
            >
              <Text strong style={{ fontSize: 12 }}>
                Deployments
              </Text>
              <Space size={6}>
                <Text type="secondary" style={{ fontSize: 11 }}>
                  Include deleted
                </Text>
                <Switch
                  size="small"
                  checked={includeDeleted}
                  onChange={setIncludeDeleted}
                />
              </Space>
            </div>
            {chatCandidates.map((d) => {
              const isDeleted = Boolean(d.deleted_at);
              return (
                <div
                  key={d.id}
                  style={{
                    padding: '8px 10px',
                    marginBottom: 6,
                    borderRadius: 4,
                    background: d.id === selectedId ? '#f0f5ff' : 'transparent',
                    border: d.id === selectedId ? '1px solid #adc6ff' : '1px solid transparent',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    cursor: isDeleted ? 'default' : 'pointer',
                    opacity: isDeleted ? 0.55 : 1,
                  }}
                  // Deleted rows can't be invoked — no select/chat.
                  onClick={() => {
                    if (isDeleted) return;
                    setSelectedId(d.id);
                  }}
                >
                  <div style={{ overflow: 'hidden' }}>
                    <div
                      style={{
                        fontSize: 13,
                        fontWeight: 500,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                        textDecoration: isDeleted ? 'line-through' : undefined,
                      }}
                    >
                      {d.id.slice(0, 8)}…
                    </div>
                    <Space size={4} style={{ marginTop: 2 }}>
                      <Tag
                        color={STATUS_COLOR[d.status] || 'default'}
                        style={{ fontSize: 10, marginRight: 0 }}
                      >
                        {d.status}
                      </Tag>
                      {isDeleted && (
                        <Tag color="default" style={{ fontSize: 10, marginRight: 0 }}>
                          deleted
                        </Tag>
                      )}
                    </Space>
                  </div>
                  {!isDeleted && (
                    <Button
                      type="text"
                      size="small"
                      icon={<DeleteOutlined />}
                      danger
                      onClick={(e) => {
                        e.stopPropagation();
                        handleDelete(d);
                      }}
                    />
                  )}
                </div>
              );
            })}
          </div>

          {/* Center: chat */}
          <div
            style={{
              background: '#fff',
              borderRadius: 6,
              border: '1px solid #f0f0f0',
              display: 'flex',
              flexDirection: 'column',
              height: 'calc(100vh - 220px)',
            }}
          >
            <div style={{ flex: 1, overflowY: 'auto', padding: 16 }}>
              {error && (
                <Alert type="error" showIcon message={error} style={{ marginBottom: 10 }} />
              )}
              {messages.length === 0 && (
                <Text type="secondary" style={{ fontSize: 12 }}>
                  Start a conversation — the agent remembers the last 20 turns of this session.
                </Text>
              )}
              {messages.map((m, i) => (
                <div
                  key={i}
                  style={{
                    marginBottom: 10,
                    padding: 10,
                    borderRadius: 6,
                    background: m.role === 'user' ? '#f0f5ff' : '#f6ffed',
                    border: '1px solid ' + (m.role === 'user' ? '#adc6ff' : '#b7eb8f'),
                  }}
                >
                  <Text strong style={{ fontSize: 11, color: '#6b7280' }}>
                    {m.role.toUpperCase()}
                  </Text>
                  <Paragraph style={{ margin: '4px 0 0 0', whiteSpace: 'pre-wrap' }}>
                    {m.content ||
                      (isStreaming && i === messages.length - 1 ? '…' : '')}
                  </Paragraph>
                </div>
              ))}
            </div>
            <div
              style={{
                borderTop: '1px solid #f0f0f0',
                padding: 12,
                display: 'flex',
                gap: 8,
              }}
            >
              <Input.TextArea
                autoSize={{ minRows: 1, maxRows: 4 }}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onPressEnter={(e) => {
                  if (!e.shiftKey) {
                    e.preventDefault();
                    void handleSend();
                  }
                }}
                placeholder="Type a message…"
                disabled={!selectedId || isStreaming}
              />
              <Button
                type="primary"
                icon={<SendOutlined />}
                loading={isStreaming}
                onClick={() => void handleSend()}
                disabled={!selectedId || !draft.trim() || isStreaming}
              >
                Send
              </Button>
              <Button onClick={clear} disabled={messages.length === 0}>
                Clear
              </Button>
            </div>
          </div>

          {/* Right: metadata */}
          <div
            style={{
              background: '#fff',
              borderRadius: 6,
              padding: 12,
              border: '1px solid #f0f0f0',
            }}
          >
            <Text strong style={{ fontSize: 12, display: 'block', marginBottom: 8 }}>
              Session
            </Text>
            {selected ? (
              <Space direction="vertical" size={6} style={{ width: '100%' }}>
                <div>
                  <Text type="secondary" style={{ fontSize: 11 }}>
                    Deployment
                  </Text>
                  <div style={{ fontSize: 12, fontFamily: 'monospace' }}>{selected.id}</div>
                </div>
                <div>
                  <Text type="secondary" style={{ fontSize: 11 }}>
                    Runtime
                  </Text>
                  <div
                    style={{
                      fontSize: 11,
                      fontFamily: 'monospace',
                      wordBreak: 'break-all',
                    }}
                  >
                    {(selected.agentcore_resources as { runtime_arn?: string } | null | undefined)
                      ?.runtime_arn ?? '—'}
                  </div>
                </div>
                <div>
                  <Text type="secondary" style={{ fontSize: 11 }}>
                    Session id
                  </Text>
                  <div
                    style={{
                      fontSize: 11,
                      fontFamily: 'monospace',
                      wordBreak: 'break-all',
                    }}
                  >
                    {sessionId || '(not started)'}
                  </div>
                </div>
                <div>
                  <Text type="secondary" style={{ fontSize: 11 }}>
                    Status
                  </Text>
                  <div>
                    <Badge
                      color={STATUS_COLOR[selected.status] || 'default'}
                      text={selected.status}
                    />
                  </div>
                </div>
              </Space>
            ) : (
              <Text type="secondary" style={{ fontSize: 12 }}>
                Select a deployment.
              </Text>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
