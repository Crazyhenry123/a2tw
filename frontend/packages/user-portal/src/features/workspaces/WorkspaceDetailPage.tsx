import React, { useState, useRef, useEffect, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  Card, Descriptions, Typography, Button, Modal, Select, Progress,
  Space, Spin, Popconfirm, Form, Input, Slider, InputNumber, Tag,
  Avatar, Divider, Collapse, Tabs, Drawer, Badge, List, message,
} from 'antd';
import {
  PlusOutlined, DeleteOutlined, RobotOutlined, SafetyCertificateOutlined,
  UserOutlined, SendOutlined, LoadingOutlined, SettingOutlined, ApartmentOutlined,
  ThunderboltOutlined, CheckCircleOutlined, CloseCircleOutlined, BookOutlined, StarOutlined, StarFilled, RollbackOutlined, EditOutlined,
  MessageOutlined,
} from '@ant-design/icons';
import WorkspaceChatPage from './WorkspaceChatPage';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  useWorkspace, useWorkspaceReadiness, useAssignMob, useRemoveMob, useMobs,
  useAssignKnowledgeBase, useRemoveKnowledgeBase, useUpdateWorkspace,
  useBedrockModels, useExpertAgentConfig, useSaveExpertAgentConfig,
  useCreateSession, useSession, useWorkspaceSessions, useSendMessage, useProposal, useConfirmProposal, useWorkspaceProposals,
  getBaseUrl, getAuthUserId, useMemories, useDeleteMemory, useClearMemories,
  apiClient,
  useDataSources, useBindDataSourceToWorkspace, useUnbindDataSourceFromWorkspace,
  useSessionBudget, useExtendBudget,
  useCheckpoints, useCreateCheckpoint, useRollback,
  useAgentContext,
  usePackageList,
  type SessionBudget,
} from '@a2tw/api-client';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { PageHeader, StatusBadge } from '@a2tw/design-system';

const { Text, Title } = Typography;
const { TextArea } = Input;

const md: any = {
  h1: (p: any) => <h3 style={{ margin: '14px 0 6px', fontSize: 16, fontWeight: 600 }}>{p.children}</h3>,
  h2: (p: any) => <h4 style={{ margin: '12px 0 4px', fontSize: 15, fontWeight: 600 }}>{p.children}</h4>,
  h3: (p: any) => <h4 style={{ margin: '10px 0 4px', fontSize: 14, fontWeight: 600 }}>{p.children}</h4>,
  p: (p: any) => <p style={{ margin: '5px 0', lineHeight: 1.6 }}>{p.children}</p>,
  ul: (p: any) => <ul style={{ margin: '4px 0', paddingLeft: 20 }}>{p.children}</ul>,
  ol: (p: any) => <ol style={{ margin: '4px 0', paddingLeft: 20 }}>{p.children}</ol>,
  li: (p: any) => <li style={{ marginBottom: 3, lineHeight: 1.5 }}>{p.children}</li>,
  code: ({ inline, children, ...props }: any) => inline
    ? <code style={{ background: 'var(--ant-color-fill-tertiary)', padding: '1px 5px', borderRadius: 4, fontSize: 13, fontFamily: 'monospace' }} {...props}>{children}</code>
    : <pre style={{ background: 'var(--ant-color-fill-secondary)', padding: 10, borderRadius: 8, overflow: 'auto', fontSize: 13, lineHeight: 1.4, fontFamily: 'monospace', margin: '6px 0' }}><code {...props}>{children}</code></pre>,
  blockquote: (p: any) => <blockquote style={{ borderLeft: '3px solid var(--ant-color-primary)', paddingLeft: 12, margin: '6px 0', color: 'var(--ant-color-text-secondary)' }}>{p.children}</blockquote>,
  strong: (p: any) => <strong style={{ fontWeight: 600 }}>{p.children}</strong>,
  hr: () => <Divider style={{ margin: '10px 0' }} />,
};

interface ChatMessage { role: string; content: string; timestamp: string; }

// -- Agent Context sidebar panel --
// Surfaces the workspace resources the Expert Agent can see before chatting —
// skills, MCPs, KBs, data sources, guardrails — sourced from
// /api/v1/sessions/context/{workspace_id} which mirrors the engine's
// build_workspace_context() output.
function AgentContextPanel({ loading, ctx }: { loading: boolean; ctx: any }) {
  if (loading) return <div style={{ padding: 8 }}><Spin size="small" /></div>;
  if (!ctx) return <Text type="secondary" style={{ fontSize: 12 }}>Agent context unavailable.</Text>;

  const groups: Array<{ key: string; title: string; items: any[]; render?: (it: any) => string }> = [
    { key: 'skills', title: 'Skills', items: ctx.bound_skills ?? [] },
    { key: 'mcps', title: 'MCP Servers', items: ctx.mcp_servers ?? [] },
    { key: 'kbs', title: 'Knowledge Bases', items: ctx.knowledge_bases ?? [] },
    {
      key: 'datasources', title: 'Data Sources', items: ctx.data_sources ?? [],
      render: (d) => `${d.name}${d.source_type ? ` (${d.source_type})` : ''}`,
    },
    {
      key: 'guardrails', title: 'Guardrails', items: ctx.guardrails ?? [],
      render: (g) => `${g.name}${g.is_mandatory ? ' • mandatory' : ''}`,
    },
  ];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <Text type="secondary" style={{ fontSize: 11 }}>
        {(ctx.mobs ?? []).length} MOB{(ctx.mobs ?? []).length === 1 ? '' : 's'} ·{' '}
        {(ctx.agents ?? []).length} agent{(ctx.agents ?? []).length === 1 ? '' : 's'}
      </Text>
      {groups.map((g) => (
        <div key={g.key}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 }}>
            <Text strong style={{ fontSize: 12 }}>{g.title}</Text>
            <Tag style={{ fontSize: 10, marginRight: 0 }}>{g.items.length}</Tag>
          </div>
          {g.items.length === 0 ? (
            <Text type="secondary" style={{ fontSize: 11 }}>None</Text>
          ) : (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 3 }}>
              {g.items.slice(0, 6).map((it: any, i: number) => (
                <Tag key={it.id ?? i} style={{ fontSize: 10, marginRight: 0 }}>
                  {g.render ? g.render(it) : (it.name ?? it.id)}
                </Tag>
              ))}
              {g.items.length > 6 && <Tag style={{ fontSize: 10, marginRight: 0 }}>+{g.items.length - 6}</Tag>}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function WorkspaceDetailPage() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const navigate = useNavigate();
  const { data: workspace, isLoading } = useWorkspace(workspaceId!);
  const { data: readiness } = useWorkspaceReadiness(workspaceId!);
  const { data: mobsData } = useMobs();
  const assignMob = useAssignMob();
  const removeMob = useRemoveMob();
  const updateWorkspace = useUpdateWorkspace();
  const { data: modelsData } = useBedrockModels();
  const { data: expertConfig } = useExpertAgentConfig(workspaceId!);
  const saveExpertConfig = useSaveExpertAgentConfig();
  const [expertForm] = Form.useForm();
  const createSession = useCreateSession();
  const sendMessage = useSendMessage();
  const confirmProposal = useConfirmProposal();
  // Watch the workspace's package list so we can derive the *real* state
  // of a confirmed proposal (confirmed → built → build_failed → signed
  // → deployed). The proposal row alone stays at "confirmed" forever,
  // which silently hides downstream build failures from the user.
  const { data: packages } = usePackageList(workspaceId);
  // Every proposal this workspace has ever had — newest-first. The
  // Expert Agent can spin up a new session + proposal at any time
  // (even after a deploy), so the UI must surface the full history
  // instead of pretending "one workspace = one proposal".
  const { data: allProposals } = useWorkspaceProposals(workspaceId);
  const [sessionId, setSessionId] = useState('');
  const [inputValue, setInputValue] = useState('');
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamingText, setStreamingText] = useState('');
  const queryClient = useQueryClient();
  const { data: session } = useSession(sessionId);
  const [streamedProposalId, setStreamedProposalId] = useState<string>('');
  const proposalId = session?.proposal_id || streamedProposalId || '';
  const { data: previousSessions } = useWorkspaceSessions(workspaceId!);
  const sessionRestored = useRef(false);
  useEffect(() => {
    if (sessionRestored.current || sessionId) return;
    if (previousSessions && previousSessions.length > 0) {
      const latest = previousSessions[0];
      sessionRestored.current = true;
      setSessionId(latest.id);
      if (latest.messages?.length) setChatMessages(latest.messages);
    }
  }, [previousSessions, sessionId]);
  const { data: proposal } = useProposal(proposalId);
  const { data: wsMemoryData } = useMemories('workspace', workspaceId);
  const { data: agentCtx, isLoading: agentCtxLoading } = useAgentContext(workspaceId);
  const deleteMemory = useDeleteMemory();
  const clearWsMemories = useClearMemories();
  const [assignModalOpen, setAssignModalOpen] = useState(false);
  const [selectedMobId, setSelectedMobId] = useState('');
  const [activeTab, setActiveTab] = useState('chat');

  // Surface a one-time toast + soft nudge to the Proposal tab when
  // the Expert Agent finishes generating a proposal. Users otherwise
  // have to click around to discover the proposal tab lit up.
  const lastAnnouncedProposal = useRef<string>('');
  useEffect(() => {
    if (proposalId && proposalId !== lastAnnouncedProposal.current) {
      lastAnnouncedProposal.current = proposalId;
      // Don't toast on session hydration (refresh while a proposal
      // already existed) — only on first emergence this mount.
      if (isStreaming || chatMessages.length > 0) {
        message.success({
          content: (
            <span>
              Proposal ready — open the{' '}
              <a
                onClick={(e) => {
                  e.preventDefault();
                  setActiveTab('proposal');
                }}
                style={{ cursor: 'pointer' }}
              >
                Proposal tab
              </a>{' '}
              to review.
            </span>
          ),
          duration: 8,
        });
      }
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [proposalId]);
  const assignKB = useAssignKnowledgeBase();
  const removeKB = useRemoveKnowledgeBase();
  const [kbModalOpen, setKbModalOpen] = useState(false);
  const [selectedKbId, setSelectedKbId] = useState('');
  const { data: allDataSources } = useDataSources();
  const { data: budget, refetch: refetchBudget } = useSessionBudget(sessionId || undefined);
  const extendBudget = useExtendBudget();
  // Evaluation is now invoked from PackageReviewPage (part of the
  // canonical sign-off gate). Historical eval runs can still be viewed
  // from the Workspace → Evaluation tab; we don't carry transient
  // eval-result state on this page anymore.
  const bindDsToWs = useBindDataSourceToWorkspace();
  const unbindDsFromWs = useUnbindDataSourceFromWorkspace();
  const [dsModalOpen, setDsModalOpen] = useState(false);
  const [selectedDsId, setSelectedDsId] = useState('');
  const [editingName, setEditingName] = useState(false);
  const [nameValue, setNameValue] = useState('');
  const [editingDescription, setEditingDescription] = useState(false);
  const [descriptionValue, setDescriptionValue] = useState('');
  const [editingScenario, setEditingScenario] = useState(false);
  const [scenarioValue, setScenarioValue] = useState('');
  const [checkpointDrawerOpen, setCheckpointDrawerOpen] = useState(false);
  const { data: checkpointsData } = useCheckpoints(sessionId);
  const createCheckpoint = useCreateCheckpoint();
  const rollback = useRollback();
  const checkpoints = (checkpointsData as any)?.checkpoints ?? (Array.isArray(checkpointsData) ? checkpointsData : []);
  const { data: kbCatalog } = useQuery({
    queryKey: ['user', 'resource-catalog', 'knowledge_base'],
    queryFn: () => apiClient.get<{ items: Array<{ catalog_id: string; resource_id: string; resource_name: string; description: string; dept_enabled: boolean }> }>(
      '/api/v1/profile/resources/catalog', { params: { resource_type: 'knowledge_base' } }
    ).then((r) => r.data),
  });
  const chatContainerRef = useRef<HTMLDivElement>(null);
  const hasScrolledInitially = useRef(false);

  // Scroll to bottom when container mounts with existing messages
  const chatRefCallback = useCallback((node: HTMLDivElement | null) => {
    (chatContainerRef as any).current = node;
    if (node && chatMessages.length > 0 && !hasScrolledInitially.current) {
      setTimeout(() => { node.scrollTop = node.scrollHeight; }, 50);
      hasScrolledInitially.current = true;
    }
  }, [chatMessages.length]);

  // Scroll on new messages if near bottom
  useEffect(() => {
    const el = chatContainerRef.current;
    if (!el || chatMessages.length === 0) return;
    const isNearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 120;
    if (isNearBottom) el.scrollTop = el.scrollHeight;
  }, [chatMessages.length, streamingText]);

  const streamResponse = useCallback(async (sid: string, content: string) => {
    setIsStreaming(true); setStreamingText(''); let fullText = '';
    try {
      const resp = await fetch(`${getBaseUrl().replace(/\/$/, '')}/api/v1/sessions/${sid}/stream`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Dev-User-Id': getAuthUserId() || '' },
        body: JSON.stringify({ content }),
      });
      if (!resp.ok || !resp.body) throw new Error(`${resp.status}`);
      const reader = resp.body.getReader(); const decoder = new TextDecoder(); let buf = ''; let currentEvent = 'chunk';
      while (true) {
        const { done, value } = await reader.read(); if (done) break;
        buf += decoder.decode(value, { stream: true }); const lines = buf.split('\n'); buf = lines.pop() || '';
        for (const ln of lines) {
          if (ln.startsWith('event: ')) {
            currentEvent = ln.slice(7).trim();
          } else if (ln.startsWith('data: ')) {
            const rawData = ln.slice(6);
            if (currentEvent === 'chunk') {
              try { const d = JSON.parse(rawData); if (typeof d === 'string') { fullText += d; setStreamingText(fullText); } } catch {}
            } else if (currentEvent === 'proposal') {
              try {
                const p = JSON.parse(rawData);
                if (p?.proposal_id) {
                  setStreamedProposalId(p.proposal_id);
                  queryClient.invalidateQueries({ queryKey: ['sessions', sid] });
                  queryClient.invalidateQueries({ queryKey: ['proposals', p.proposal_id] });
                }
              } catch {}
            } else if (currentEvent === 'done') {
              try {
                const d = JSON.parse(rawData);
                if (d?.proposal_id) {
                  setStreamedProposalId(d.proposal_id);
                  queryClient.invalidateQueries({ queryKey: ['sessions', sid] });
                  queryClient.invalidateQueries({ queryKey: ['proposals', d.proposal_id] });
                }
              } catch {}
            } else if (currentEvent === 'guardrail_blocked') {
              try {
                const g = JSON.parse(rawData);
                const scope = g.scope || 'input';
                const reasons = (g.violations || []).map((v: any) => v.subtype || v.type || 'policy').join(', ');
                fullText = scope === 'input'
                  ? `\u26d4 **Message blocked by guardrail**\n\nYour message was blocked before reaching the AI.\n**Reason:** ${reasons}`
                  : `\u26d4 **Response filtered by guardrail**\n\nThe AI response was filtered for safety.\n**Reason:** ${reasons}`;
                setStreamingText(fullText);
              } catch {}
            } else if (currentEvent === 'budget') {
              try { refetchBudget(); } catch {}
            }
          }
        }
      }
    } catch {
      try { const u = await sendMessage.mutateAsync({ sessionId: sid, content }); if (u?.messages?.length) { setChatMessages(u.messages); setIsStreaming(false); setStreamingText(''); return; } }
      catch { fullText = 'Failed to get a response. Please try again.'; }
    }
    if (fullText) setChatMessages((p) => [...p, { role: 'assistant', content: fullText, timestamp: new Date().toISOString() }]);
    setIsStreaming(false); setStreamingText('');
  }, [sendMessage, queryClient]);

  const handleSend = async () => {
    const content = inputValue.trim(); if (!content || isStreaming) return;
    setInputValue(''); setChatMessages((p) => [...p, { role: 'user', content, timestamp: new Date().toISOString() }]);
    if (!sessionId) { try { const s = await createSession.mutateAsync({ workspace_id: workspaceId!, initial_message: '' }); setSessionId(s.id); await streamResponse(s.id, content); } catch { message.error('Failed to start session'); } }
    else { await streamResponse(sessionId, content); }
  };
  const handleKeyDown = (e: React.KeyboardEvent) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend(); } };
  const handleSaveConfig = async () => { try { const v = await expertForm.validateFields(); await saveExpertConfig.mutateAsync({ workspaceId: workspaceId!, ...v }); message.success('Configuration saved'); } catch (err: any) { if (!err?.errorFields) message.error('Failed to save'); } };
  const handleAssignMob = async () => { if (!selectedMobId) return; await assignMob.mutateAsync({ wsId: workspace!.id, mobId: selectedMobId }); message.success('Team assigned'); setAssignModalOpen(false); setSelectedMobId(''); };
  const handleAssignKB = async () => { if (!selectedKbId) return; await assignKB.mutateAsync({ wsId: workspace!.id, kbId: selectedKbId }); message.success('Knowledge base assigned'); setKbModalOpen(false); setSelectedKbId(''); };

  if (isLoading || !workspace) return <div style={{ display: 'flex', justifyContent: 'center', padding: 64 }}><Spin size="large" /></div>;
  const allMobs = mobsData?.items ?? [];
  const assignedMobs = allMobs.filter((m) => (workspace.mob_ids ?? []).includes(m.id));
  const availableMobs = allMobs.filter((m) => !(workspace.mob_ids ?? []).includes(m.id));
  const models = modelsData?.models ?? [];
  const isBusy = createSession.isPending || isStreaming;

  return (
    <div style={{ height: 'calc(100vh - 80px)', display: 'flex', flexDirection: 'column' }}>
      <div style={{ flexShrink: 0, padding: '0 0 8px' }}>
        <PageHeader title={workspace.name} subtitle={workspace.business_scenario}
          breadcrumbs={[{ title: 'Workspaces', href: '/workspaces' }, { title: workspace.name }]}
          extra={<StatusBadge status={workspace.status} />} />
      </div>

      {/* Pipeline progress banner — visible from every tab so the user
          always knows the next step. Derives state from the latest
          package for this proposal so a built-then-ignored workspace
          still surfaces "ready to sign" months later. */}
      {(() => {
        if (!proposalId) return null;
        const pkg = (packages ?? [])
          .filter((p) => p.proposal_id === proposalId)
          .sort((a, b) => {
            const at = a.built_at ? new Date(a.built_at).getTime() : 0;
            const bt = b.built_at ? new Date(b.built_at).getTime() : 0;
            return bt - at;
          })[0];
        if (!pkg) return null;
        const goToPackage = () =>
          navigate(`/workspaces/${workspaceId}/proposals/${proposalId}/package`);
        if (pkg.status === 'build_failed') {
          return (
            <div style={{
              background: '#fff7e6', border: '1px solid #ffd591', borderRadius: 8,
              padding: '8px 14px', marginBottom: 8,
              display: 'flex', alignItems: 'center', justifyContent: 'space-between',
              flexShrink: 0,
            }}>
              <Text>⚠️ Package built with findings — review + repair required.</Text>
              <Button type="primary" size="small" onClick={goToPackage}>
                Review package →
              </Button>
            </div>
          );
        }
        if (pkg.status === 'built') {
          return (
            <div style={{
              background: '#e6f7ff', border: '1px solid #91d5ff', borderRadius: 8,
              padding: '8px 14px', marginBottom: 8,
              display: 'flex', alignItems: 'center', justifyContent: 'space-between',
              flexShrink: 0,
            }}>
              <Text>✅ Package is built and ready to sign.</Text>
              <Button type="primary" size="small" onClick={goToPackage}>
                Review + sign →
              </Button>
            </div>
          );
        }
        if (pkg.status === 'signed') {
          return (
            <div style={{
              background: '#f0f5ff', border: '1px solid #adc6ff', borderRadius: 8,
              padding: '8px 14px', marginBottom: 8,
              display: 'flex', alignItems: 'center', justifyContent: 'space-between',
              flexShrink: 0,
            }}>
              <Text>🔒 Package signed — ready to deploy.</Text>
              <Button type="primary" size="small" onClick={goToPackage}>
                Open package →
              </Button>
            </div>
          );
        }
        if (pkg.status === 'deployed') {
          return (
            <div style={{
              background: '#f6ffed', border: '1px solid #b7eb8f', borderRadius: 8,
              padding: '8px 14px', marginBottom: 8,
              display: 'flex', alignItems: 'center', justifyContent: 'space-between',
              flexShrink: 0,
            }}>
              <Text>
                🚀 This proposal is deployed. The workspace stays open —
                you can chat with the Expert Agent to draft a new proposal
                anytime.
              </Text>
              <Space>
                {pkg.deployment_id && (
                  <Button type="link" size="small" onClick={() => navigate(`/deployments/${pkg.deployment_id}`)}>
                    View deployment →
                  </Button>
                )}
                <Button
                  type="primary"
                  size="small"
                  onClick={() => {
                    setSessionId('');
                    setChatMessages([]);
                    setStreamingText('');
                    setStreamedProposalId('');
                    setActiveTab('chat');
                  }}
                >
                  Start new proposal
                </Button>
              </Space>
            </div>
          );
        }
        return null;
      })()}

      <Tabs activeKey={activeTab} onChange={setActiveTab} size="small" style={{ flex: 1, minHeight: 0 }} items={[
        {
          key: 'chat',
          label: <span><RobotOutlined style={{ marginRight: 4 }} />Expert Agent</span>,
          children: (
            <div style={{ display: 'flex', gap: 16, height: 'calc(100vh - 160px)' }}>
              {/* Chat */}
              <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0 }}>
                <Card style={{ flex: 1, display: 'flex', flexDirection: 'column' }}
                  styles={{ body: { flex: 1, display: 'flex', flexDirection: 'column', padding: 0, overflow: 'hidden' } }}>
                  {/* Chat header with checkpoint toggle + new-session escape hatch */}
                  <div style={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: 8, padding: '6px 12px', borderBottom: '1px solid var(--ant-color-border-secondary, #f0f0f0)', flexShrink: 0 }}>
                    {/* Escape hatch for sessions with stale/blocked transcripts
                        (e.g. old guardrail-rejected responses baked in before a
                        platform fix). Keeps the original session in history; a
                        fresh one starts empty on the next send. */}
                    <Popconfirm
                      title="Start a new chat?"
                      description="The current conversation stays in history. Next message starts a fresh session."
                      onConfirm={() => {
                        setSessionId('');
                        setChatMessages([]);
                        setStreamingText('');
                        setStreamedProposalId('');
                        message.success('Started a fresh session.');
                      }}
                      okText="New chat"
                      disabled={!sessionId && chatMessages.length === 0}
                    >
                      <Button
                        size="small"
                        type="text"
                        icon={<PlusOutlined />}
                        disabled={!sessionId && chatMessages.length === 0}
                      >
                        New chat
                      </Button>
                    </Popconfirm>
                    <Badge count={checkpoints.length} size="small" offset={[-4, 0]}>
                      <Button size="small" type="text" icon={<BookOutlined />} onClick={() => setCheckpointDrawerOpen(true)} disabled={!sessionId}>
                        Checkpoints
                      </Button>
                    </Badge>
                  </div>
                  <div ref={chatRefCallback} style={{ height: 'calc(100vh - 290px)', overflowY: 'auto', padding: '16px 20px' }}>
                    {chatMessages.length === 0 && !isStreaming ? (
                      <div style={{ textAlign: 'center', paddingTop: 60 }}>
                        <div style={{ width: 64, height: 64, borderRadius: 16, background: 'linear-gradient(135deg, #1B65F1, #6366F1)', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', marginBottom: 16 }}>
                          <RobotOutlined style={{ fontSize: 32, color: '#fff' }} />
                        </div>
                        <Title level={4} style={{ margin: '0 0 8px' }}>Expert Agent</Title>
                        <Text type="secondary" style={{ maxWidth: 420, display: 'inline-block' }}>Describe the multi-agent system you want to build.</Text>
                        <div style={{ marginTop: 20, display: 'flex', gap: 8, justifyContent: 'center', flexWrap: 'wrap' }}>
                          {['Analyze CSV sales data', 'Build a support triage system', 'Create a code review pipeline'].map((s) => (
                            <Tag key={s} style={{ cursor: 'pointer', padding: '5px 12px', borderRadius: 16, fontSize: 13 }} onClick={() => setInputValue(s)}>{s}</Tag>
                          ))}
                        </div>
                      </div>
                    ) : (
                      <>
                        {chatMessages.map((msg, i) => {
                          const isBlocked = msg.role === 'assistant' && (msg.content.includes('blocked by') || msg.content.includes('filtered by'));
                          return (
                          <div key={i} style={{ display: 'flex', gap: 10, marginBottom: 14, flexDirection: msg.role === 'user' ? 'row-reverse' : 'row', alignItems: 'flex-start' }}>
                            <Avatar size={30} icon={msg.role === 'user' ? <UserOutlined /> : isBlocked ? <SafetyCertificateOutlined /> : <RobotOutlined />}
                              style={{ backgroundColor: msg.role === 'user' ? '#1B65F1' : isBlocked ? '#faad14' : '#6366F1', flexShrink: 0 }} />
                            <div style={{ maxWidth: '78%', padding: msg.role === 'user' ? '10px 14px' : '12px 16px',
                              borderRadius: msg.role === 'user' ? '14px 14px 4px 14px' : '14px 14px 14px 4px',
                              background: msg.role === 'user' ? '#1B65F1' : isBlocked ? '#fffbe6' : 'var(--ant-color-bg-container)',
                              color: msg.role === 'user' ? '#fff' : 'var(--ant-color-text)',
                              border: msg.role === 'user' ? 'none' : isBlocked ? '1px solid #ffe58f' : '1px solid var(--ant-color-border)', boxShadow: '0 1px 2px rgba(0,0,0,0.05)' }}>
                              {msg.role === 'user'
                                ? <div style={{ lineHeight: 1.6, whiteSpace: 'pre-wrap' }}>{msg.content}</div>
                                : <div style={{ lineHeight: 1.6 }}><Markdown remarkPlugins={[remarkGfm]} components={md}>{msg.content}</Markdown></div>}
                              <div style={{ marginTop: 4, textAlign: msg.role === 'user' ? 'right' : 'left' }}>
                                <Text style={{ fontSize: 11, color: msg.role === 'user' ? 'rgba(255,255,255,0.5)' : 'var(--ant-color-text-quaternary)' }}>{new Date(msg.timestamp).toLocaleTimeString()}</Text>
                              </div>
                            </div>
                          </div>
                          );
                        })}
                        {isStreaming && (
                          <div style={{ display: 'flex', gap: 10, marginBottom: 14, alignItems: 'flex-start' }}>
                            <Avatar size={30} icon={<RobotOutlined />} style={{ backgroundColor: '#6366F1', flexShrink: 0 }} />
                            <div style={{ maxWidth: '78%', padding: '12px 16px', borderRadius: '14px 14px 14px 4px', background: 'var(--ant-color-bg-container)', border: '1px solid var(--ant-color-border)' }}>
                              {streamingText ? <div style={{ lineHeight: 1.6 }}><Markdown remarkPlugins={[remarkGfm]} components={md}>{streamingText}</Markdown></div>
                                : <Space><LoadingOutlined spin /><Text type="secondary">Thinking...</Text></Space>}
                            </div>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                  <div style={{ borderTop: '1px solid var(--ant-color-border)', padding: '12px 12px 16px' }}>
                    {/* Token budget display */}
                    {budget && (
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, padding: '0 4px' }}>
                        <Text type="secondary" style={{ fontSize: 11 }}>
                          <ThunderboltOutlined style={{ marginRight: 4 }} />
                          Tokens: {(budget.token_spent || 0).toLocaleString()} / {(budget.token_budget || 50000).toLocaleString()}
                        </Text>
                        <Progress
                          percent={Math.min(100, Math.round(((budget.token_spent || 0) / (budget.token_budget || 50000)) * 100))}
                          size="small"
                          style={{ width: 100, marginBottom: 0 }}
                          strokeColor={budget.budget_exceeded ? '#ff4d4f' : (budget.token_spent || 0) > (budget.token_budget || 50000) * 0.8 ? '#faad14' : '#52c41a'}
                          showInfo={false}
                        />
                        {budget.budget_exceeded && (
                          <Button size="small" type="link" danger onClick={() => extendBudget.mutate({ sessionId, additionalTokens: 10000 })}>
                            Extend +10K
                          </Button>
                        )}
                      </div>
                    )}
                    <div style={{ display: 'flex', gap: 8 }}>
                      <TextArea placeholder="Describe your system..." value={inputValue} onChange={(e) => setInputValue(e.target.value)} onKeyDown={handleKeyDown}
                        autoSize={{ minRows: 1, maxRows: 4 }} style={{ flex: 1, borderRadius: 20, paddingLeft: 16 }} disabled={isStreaming} />
                      <Button type="primary" shape="circle" icon={isBusy ? <LoadingOutlined spin /> : <SendOutlined />}
                        onClick={handleSend} disabled={!inputValue.trim() || isBusy} style={{ width: 38, height: 38, flexShrink: 0, alignSelf: 'flex-end' }} />
                    </div>
                  </div>
                </Card>
              </div>

              {/* Right sidebar: Agent Context + Expert Agent + Memory */}
              <div style={{ width: 320, flexShrink: 0, overflowY: 'auto' }}>
                <Collapse defaultActiveKey={['context', 'agent']} ghost size="small" items={[
                  {
                    key: 'context', label: <Text strong style={{ fontSize: 13 }}>Agent Context</Text>,
                    children: (
                      <AgentContextPanel loading={agentCtxLoading} ctx={agentCtx} />
                    ),
                  },
                  {
                    key: 'agent', label: <Text strong style={{ fontSize: 13 }}>Expert Agent</Text>,
                    children: (
                      <Form form={expertForm} layout="vertical" size="small" initialValues={{
                        model_id: expertConfig?.model_id || 'us.anthropic.claude-opus-4-6-v1',
                        system_prompt: expertConfig?.system_prompt || '', temperature: expertConfig?.temperature ?? 0.7, max_tokens: expertConfig?.max_tokens ?? 4096,
                      }}>
                        <Form.Item name="model_id" label="Model" style={{ marginBottom: 8 }}>
                          <Select size="small" options={models.map((m) => ({ value: m.model_id.startsWith('us.') ? m.model_id : `us.${m.model_id}`, label: m.model_name }))} />
                        </Form.Item>
                        <Form.Item name="temperature" label="Temperature" style={{ marginBottom: 8 }}><Slider min={0} max={1} step={0.1} marks={{ 0: '0', 1: '1' }} /></Form.Item>
                        <Form.Item name="max_tokens" label="Max Tokens" style={{ marginBottom: 8 }}><InputNumber min={256} max={32000} step={256} style={{ width: '100%' }} size="small" /></Form.Item>
                        <Form.Item name="system_prompt" label="Custom Prompt" style={{ marginBottom: 8 }}><Input.TextArea rows={3} placeholder="Optional override..." style={{ fontFamily: 'monospace', fontSize: 11 }} /></Form.Item>
                        <Button size="small" type="primary" onClick={handleSaveConfig} loading={saveExpertConfig.isPending} block>Save Settings</Button>
                      </Form>
                    ),
                  },
                  {
                    key: 'memory', label: <Text strong style={{ fontSize: 13 }}>Memory ({wsMemoryData?.usage?.memory_count ?? 0})</Text>,
                    children: (
                      <div>
                        {wsMemoryData?.usage && (<div style={{ marginBottom: 8 }}><Text type="secondary" style={{ fontSize: 11 }}>{wsMemoryData.usage.used_display || '0 B'} / {wsMemoryData.usage.limit_display || '10.0 MB'}</Text><Progress percent={wsMemoryData.usage.usage_percent ?? 0} size="small" /></div>)}
                        {(wsMemoryData?.memories ?? []).slice(0, 8).map((m: any) => (
                          <div key={m.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 6, gap: 4 }}>
                            <div style={{ flex: 1, minWidth: 0 }}><Tag style={{ fontSize: 10, marginBottom: 2 }}>{m.category.replace(/_/g, ' ')}</Tag><div><Text style={{ fontSize: 12 }}>{m.content.length > 80 ? m.content.slice(0, 80) + '...' : m.content}</Text></div></div>
                            <Popconfirm title="Delete?" onConfirm={() => deleteMemory.mutate(m.id)}><Button type="text" danger size="small" icon={<DeleteOutlined />} style={{ flexShrink: 0 }} /></Popconfirm>
                          </div>
                        ))}
                        {(wsMemoryData?.memories ?? []).length === 0 && <Text type="secondary" style={{ fontSize: 12 }}>No memories yet.</Text>}
                        {(wsMemoryData?.memories ?? []).length > 0 && (<Popconfirm title="Clear all?" onConfirm={() => clearWsMemories.mutate({ scope: 'workspace', workspace_id: workspaceId })}><Button size="small" type="text" danger block style={{ marginTop: 4, fontSize: 11 }}>Clear All</Button></Popconfirm>)}
                      </div>
                    ),
                  },
                ]} />
              </div>
            </div>
          ),
        },

        {
          key: 'config',
          label: <span><SettingOutlined style={{ marginRight: 4 }} />Configuration</span>,
          children: (
            <div style={{ maxWidth: 900, overflowY: 'auto', height: 'calc(100vh - 160px)', paddingRight: 8 }}>
              <Card title="Workspace" size="small" style={{ marginBottom: 16 }}>
                <Descriptions column={2} size="small">
                  <Descriptions.Item label="Name">
                    {editingName ? (
                      <Space direction="vertical" style={{ width: '100%' }}>
                        <Input value={nameValue} onChange={(e) => setNameValue(e.target.value)} size="small" />
                        <Space>
                          <Button size="small" type="primary" onClick={async () => {
                            try { await updateWorkspace.mutateAsync({ id: workspace.id, name: nameValue.trim() }); message.success('Name updated'); setEditingName(false); }
                            catch { message.error('Failed to update name'); }
                          }} loading={updateWorkspace.isPending}>Save</Button>
                          <Button size="small" onClick={() => setEditingName(false)}>Cancel</Button>
                        </Space>
                      </Space>
                    ) : (
                      <span>
                        {workspace.name || <Text type="secondary">Not set</Text>}
                        <Button type="link" size="small" icon={<EditOutlined />} onClick={() => { setNameValue(workspace.name || ''); setEditingName(true); }} />
                      </span>
                    )}
                  </Descriptions.Item>
                  <Descriptions.Item label="Status">
                    <Select value={workspace.status} size="small" style={{ width: 120 }}
                      onChange={async (val) => { try { await updateWorkspace.mutateAsync({ id: workspace.id, status: val }); message.success(`Status: ${val}`); } catch { message.error('Failed'); } }}
                      options={[{ value: 'active', label: 'Active' }, { value: 'archived', label: 'Archived' }]} />
                  </Descriptions.Item>
                  <Descriptions.Item label="Business Scenario" span={2}>
                    {editingScenario ? (
                      <Space direction="vertical" style={{ width: '100%' }}>
                        <TextArea value={scenarioValue} onChange={(e) => setScenarioValue(e.target.value)} rows={3} />
                        <Space>
                          <Button size="small" type="primary" onClick={async () => {
                            try { await updateWorkspace.mutateAsync({ id: workspace.id, business_scenario: scenarioValue.trim() }); message.success('Business scenario updated'); setEditingScenario(false); }
                            catch { message.error('Failed to update business scenario'); }
                          }} loading={updateWorkspace.isPending}>Save</Button>
                          <Button size="small" onClick={() => setEditingScenario(false)}>Cancel</Button>
                        </Space>
                      </Space>
                    ) : (
                      <span>
                        {workspace.business_scenario || <Text type="secondary">Not set</Text>}
                        <Button type="link" size="small" icon={<EditOutlined />} onClick={() => { setScenarioValue(workspace.business_scenario || ''); setEditingScenario(true); }} />
                      </span>
                    )}
                  </Descriptions.Item>
                  <Descriptions.Item label="Description" span={2}>
                    {editingDescription ? (
                      <Space direction="vertical" style={{ width: '100%' }}>
                        <TextArea value={descriptionValue} onChange={(e) => setDescriptionValue(e.target.value)} rows={3} />
                        <Space>
                          <Button size="small" type="primary" onClick={async () => {
                            try { await updateWorkspace.mutateAsync({ id: workspace.id, description: descriptionValue.trim() }); message.success('Description updated'); setEditingDescription(false); }
                            catch { message.error('Failed to update description'); }
                          }} loading={updateWorkspace.isPending}>Save</Button>
                          <Button size="small" onClick={() => setEditingDescription(false)}>Cancel</Button>
                        </Space>
                      </Space>
                    ) : (
                      <span>
                        {workspace.description || <Text type="secondary">Not set</Text>}
                        <Button type="link" size="small" icon={<EditOutlined />} onClick={() => { setDescriptionValue(workspace.description || ''); setEditingDescription(true); }} />
                      </span>
                    )}
                  </Descriptions.Item>
                </Descriptions>
                {readiness && (<div style={{ marginTop: 8 }}><Text type="secondary" style={{ fontSize: 12 }}>Readiness</Text><Progress percent={Math.round(readiness.score * 100)} size="small" status={readiness.ready ? 'success' : 'active'} /></div>)}
              </Card>

              <Card title={`MOBs (${assignedMobs.length})`} size="small" style={{ marginBottom: 16 }}
                extra={<Button size="small" type="primary" icon={<PlusOutlined />} onClick={() => setAssignModalOpen(true)}>Assign MOB</Button>}>
                {assignedMobs.map((m) => (
                  <div key={m.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                    <Space><Text>{m.name}</Text><Tag>{m.topology_type}</Tag></Space>
                    <Popconfirm title="Remove?" onConfirm={() => removeMob.mutateAsync({ wsId: workspace.id, mobId: m.id })}><Button type="text" danger size="small" icon={<DeleteOutlined />} /></Popconfirm>
                  </div>
                ))}
                {assignedMobs.length === 0 && <Text type="secondary">No MOBs assigned.</Text>}
              </Card>

              <Card title={`Knowledge Bases (${(workspace.knowledge_base_ids ?? []).length})`} size="small" style={{ marginBottom: 16 }}
                extra={<Button size="small" type="primary" icon={<PlusOutlined />} onClick={() => setKbModalOpen(true)}>Assign KB</Button>}>
                {(workspace.knowledge_base_ids ?? []).map((kbId) => {
                  const kb = (kbCatalog?.items ?? []).find((k) => k.resource_id === kbId);
                  return (
                    <div key={kbId} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                      <Text>{kb?.resource_name ?? kbId.slice(0, 8) + '…'}</Text>
                      <Popconfirm title="Remove?" onConfirm={() => removeKB.mutateAsync({ wsId: workspace.id, kbId })}><Button type="text" danger size="small" icon={<DeleteOutlined />} /></Popconfirm>
                    </div>
                  );
                })}
                {(workspace.knowledge_base_ids ?? []).length === 0 && <Text type="secondary">No knowledge bases assigned.</Text>}
              </Card>

              <Card title={`Data Sources (${(allDataSources?.items ?? []).filter((d) => d.workspace_ids.includes(workspace.id)).length})`} size="small" style={{ marginBottom: 16 }}
                extra={<Button size="small" type="primary" icon={<PlusOutlined />} onClick={() => setDsModalOpen(true)}>Assign Data Source</Button>}>
                {(allDataSources?.items ?? []).filter((d) => d.workspace_ids.includes(workspace.id)).map((ds) => (
                  <div key={ds.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                    <Space>
                      <Text>{ds.name}</Text>
                      <Tag color="cyan" style={{ fontSize: 11 }}>{ds.source_type.replace(/_/g, ' ')}</Tag>
                    </Space>
                    <Popconfirm title="Remove?" onConfirm={() => unbindDsFromWs.mutateAsync({ dsId: ds.id, workspaceId: workspace.id })}><Button type="text" danger size="small" icon={<DeleteOutlined />} /></Popconfirm>
                  </div>
                ))}
                {(allDataSources?.items ?? []).filter((d) => d.workspace_ids.includes(workspace.id)).length === 0 && <Text type="secondary">No data sources assigned.</Text>}
              </Card>
            </div>
          ),
        },
        {
          key: 'proposal',
          label: <span><ApartmentOutlined style={{ marginRight: 4 }} />Proposals{(allProposals?.length ?? 0) > 0 ? <Tag color="blue" style={{ fontSize: 11, marginLeft: 6 }}>{allProposals?.length}</Tag> : null}</span>,
          children: (
            <div style={{ overflowY: 'auto', height: 'calc(100vh - 160px)', paddingRight: 8 }}>
              {/* History strip — every proposal this workspace has
                  owned, newest first. Current chat-linked proposal is
                  highlighted; everything else is click-to-review. User
                  can always Start a new proposal from the Expert
                  Agent tab to add another entry here. */}
              {(allProposals?.length ?? 0) > 0 && (
                <Card
                  size="small"
                  title={
                    <Space>
                      <Text strong>All proposals ({allProposals?.length})</Text>
                      <Text type="secondary" style={{ fontSize: 11 }}>
                        To add a new one, chat with the Expert Agent on the left.
                      </Text>
                    </Space>
                  }
                  style={{ marginBottom: 16 }}
                >
                  <List
                    size="small"
                    dataSource={allProposals ?? []}
                    renderItem={(p) => {
                      const pkg = (packages ?? [])
                        .filter((pk) => pk.proposal_id === p.id)
                        .sort((a, b) => {
                          const at = a.built_at ? new Date(a.built_at).getTime() : 0;
                          const bt = b.built_at ? new Date(b.built_at).getTime() : 0;
                          return bt - at;
                        })[0];
                      const tag = (() => {
                        if (p.status !== 'confirmed') return <Tag>{p.status}</Tag>;
                        if (!pkg) return <Tag color="blue">confirmed · packaging…</Tag>;
                        switch (pkg.status) {
                          case 'build_failed': return <Tag color="orange">build failed</Tag>;
                          case 'built': return <Tag color="blue">ready to sign</Tag>;
                          case 'signed': return <Tag color="geekblue">ready to deploy</Tag>;
                          case 'deployed': return <Tag color="green">deployed</Tag>;
                          default: return <Tag>{pkg.status}</Tag>;
                        }
                      })();
                      const isCurrent = p.id === proposalId;
                      const cta = pkg?.status === 'deployed' && pkg.deployment_id
                        ? { label: 'View deployment', href: `/deployments/${pkg.deployment_id}` }
                        : pkg
                          ? { label: 'Review package →', href: `/workspaces/${workspaceId}/proposals/${p.id}/package` }
                          : { label: 'Edit proposal →', href: `/workspaces/${workspaceId}/proposals/${p.id}/edit` };
                      return (
                        <List.Item
                          style={{
                            background: isCurrent ? 'var(--ant-color-primary-bg, #e6f4ff)' : undefined,
                            borderRadius: 6,
                            padding: '8px 12px',
                          }}
                          actions={[
                            <Button
                              key="cta"
                              type="link"
                              size="small"
                              onClick={() => navigate(cta.href)}
                            >
                              {cta.label}
                            </Button>,
                          ]}
                        >
                          <List.Item.Meta
                            title={
                              <Space size={8}>
                                {tag}
                                <Text strong style={{ fontSize: 13 }}>
                                  v{p.version} · {p.system_type || 'multi-agent'}
                                </Text>
                                {isCurrent && (
                                  <Tag color="purple" style={{ fontSize: 11 }}>current chat</Tag>
                                )}
                              </Space>
                            }
                            description={
                              <Text type="secondary" style={{ fontSize: 11 }}>
                                {p.created_at ? new Date(p.created_at).toLocaleString() : ''}
                                {p.summary ? ` · ${p.summary.slice(0, 120)}` : ''}
                              </Text>
                            }
                          />
                        </List.Item>
                      );
                    }}
                  />
                </Card>
              )}

              {!proposalId ? (
                <div style={{ textAlign: 'center', padding: (allProposals?.length ?? 0) > 0 ? 20 : 60 }}>
                  <ApartmentOutlined style={{ fontSize: 48, color: '#d1d5db', marginBottom: 16 }} />
                  <Title level={5} style={{ color: '#6b7280' }}>
                    {(allProposals?.length ?? 0) > 0
                      ? 'No active proposal in this chat'
                      : 'No Proposal Yet'}
                  </Title>
                  <Text type="secondary">
                    Chat with the Expert Agent to generate a system architecture proposal.
                    {(allProposals?.length ?? 0) > 0 && ' Previous proposals are above.'}
                  </Text>
                </div>
              ) : !proposal ? <Spin size="large" style={{ display: 'block', margin: '64px auto' }} /> : (
                <div>
                  {/* Summary bar */}
                  <Card size="small" style={{ marginBottom: 16 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <Descriptions column={4} size="small" style={{ flex: 1 }}>
                        <Descriptions.Item label="Type"><Tag color="blue">{proposal.system_type}</Tag></Descriptions.Item>
                        <Descriptions.Item label="Pattern"><Tag>{(proposal.architecture as any)?.pattern}</Tag></Descriptions.Item>
                        <Descriptions.Item label="Agents">{proposal.architecture?.agents?.length ?? 0}</Descriptions.Item>
                        <Descriptions.Item label="Status">
                          {/* Composite status: the proposal row stays at
                              "confirmed" forever, which silently hides
                              downstream build/sign/deploy failures. We
                              look up the latest package for this
                              proposal and surface the real state. */}
                          {(() => {
                            if (proposal.status !== 'confirmed') {
                              return <Tag color="default">{proposal.status}</Tag>;
                            }
                            const pkg = (packages ?? [])
                              .filter((p) => p.proposal_id === proposalId)
                              .sort((a, b) => {
                                const at = a.built_at ? new Date(a.built_at).getTime() : 0;
                                const bt = b.built_at ? new Date(b.built_at).getTime() : 0;
                                return bt - at;
                              })[0];
                            if (!pkg) {
                              return <Tag color="blue">confirmed · packaging…</Tag>;
                            }
                            switch (pkg.status) {
                              case 'build_failed':
                                return <Tag color="orange">build failed · repair needed</Tag>;
                              case 'built':
                                return <Tag color="blue">packaged · ready to sign</Tag>;
                              case 'signed':
                                return <Tag color="geekblue">signed · ready to deploy</Tag>;
                              case 'deployed':
                                return <Tag color="green">deployed</Tag>;
                              default:
                                return <Tag>{pkg.status}</Tag>;
                            }
                          })()}
                        </Descriptions.Item>
                      </Descriptions>
                      {proposal.status !== 'confirmed'
                        ? <Space>
                            <Button
                              onClick={() => navigate(`/workspaces/${workspaceId}/proposals/${proposalId}/edit`)}
                              data-testid="workspace-edit-proposal"
                            >
                              Edit Proposal
                            </Button>
                            <Button
                              type="primary"
                              loading={confirmProposal.isPending}
                              onClick={async () => {
                                try {
                                  await confirmProposal.mutateAsync(proposalId);
                                  message.success('Confirmed');
                                } catch (e: any) {
                                  const status = e?.response?.status;
                                  const data = e?.response?.data;
                                  if (status === 400 && Array.isArray(data?.findings)) {
                                    message.error('Cannot confirm — critical findings remain. Opening editor.');
                                    navigate(`/workspaces/${workspaceId}/proposals/${proposalId}/edit`);
                                    return;
                                  }
                                  message.error(data?.detail || 'Failed to confirm proposal');
                                }
                              }}
                            >
                              Confirm Proposal
                            </Button>
                          </Space>
                        : (
                          // Canonical path — every confirmed proposal
                          // funnels through PackageReviewPage so the
                          // user reviews + signs before deploy. The old
                          // free-standing green "Deploy" skipped that
                          // gate entirely (and the Run Evaluation gate
                          // was enforced only on that button, so going
                          // through the proper path bypassed it too).
                          <Space>
                            <Button
                              type="primary"
                              icon={<SafetyCertificateOutlined />}
                              onClick={() =>
                                navigate(
                                  `/workspaces/${workspaceId}/proposals/${proposalId}/package`,
                                )
                              }
                            >
                              Review Package →
                            </Button>
                          </Space>
                        )}
                    </div>

                    {/* Evaluation is now invoked from PackageReviewPage.
                        Summary + deep-dive drawer removed from here
                        to keep the canonical flow single-path. */}

                    {proposal.resource_estimate && (
                      <div style={{ display: 'flex', gap: 24, marginTop: 12, paddingTop: 12, borderTop: '1px solid #f0f0f0' }}>
                        {proposal.resource_estimate.monthly_cost_usd != null && <div><Text type="secondary" style={{ fontSize: 11 }}>Est. Cost</Text><div style={{ fontWeight: 600 }}>${proposal.resource_estimate.monthly_cost_usd}/mo</div></div>}
                        {proposal.resource_estimate.avg_latency_ms != null && <div><Text type="secondary" style={{ fontSize: 11 }}>Avg Latency</Text><div style={{ fontWeight: 600 }}>{proposal.resource_estimate.avg_latency_ms}ms</div></div>}
                        {proposal.resource_estimate.tokens_per_request != null && <div><Text type="secondary" style={{ fontSize: 11 }}>Tokens/Req</Text><div style={{ fontWeight: 600 }}>{proposal.resource_estimate.tokens_per_request.toLocaleString()}</div></div>}
                      </div>
                    )}
                  </Card>

                  {/* Visual architecture diagram */}
                  <Card title="System Architecture" size="small" style={{ marginBottom: 16 }}>
                    <div style={{ position: 'relative', padding: '24px 0', minHeight: 200 }}>
                      {/* Agent nodes */}
                      <div style={{ display: 'flex', justifyContent: 'center', gap: 32, flexWrap: 'wrap' }}>
                        {(proposal.architecture?.agents ?? []).map((agent: any, idx: number) => {
                          const colors = ['#1B65F1', '#6366F1', '#22C55E', '#F59E0B', '#EF4444', '#06B6D4', '#8B5CF6', '#EC4899'];
                          const c = colors[idx % colors.length];
                          return (
                            <div key={idx} style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8, minWidth: 140 }}>
                              <div style={{
                                width: 80, height: 80, borderRadius: 16, background: `${c}15`, border: `2px solid ${c}`,
                                display: 'flex', alignItems: 'center', justifyContent: 'center',
                              }}>
                                <RobotOutlined style={{ fontSize: 28, color: c }} />
                              </div>
                              <div style={{ textAlign: 'center' }}>
                                <div style={{ fontWeight: 600, fontSize: 13 }}>{agent.name}</div>
                                <div style={{ fontSize: 11, color: '#6b7280', maxWidth: 160 }}>{agent.role}</div>
                                {agent.model && <Tag style={{ fontSize: 10, marginTop: 4 }}>{agent.model.split('.').pop()}</Tag>}
                              </div>
                            </div>
                          );
                        })}
                      </div>

                      {/* Connection arrows */}
                      {(proposal.architecture?.connections ?? []).length > 0 && (
                        <div style={{ marginTop: 20, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6 }}>
                          <Divider style={{ margin: '8px 0', fontSize: 12, color: '#9ca3af' }}>Data Flow</Divider>
                          {(proposal.architecture?.connections ?? []).map((conn: any, i: number) => (
                            <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, color: '#6b7280' }}>
                              <Tag color="blue" style={{ margin: 0 }}>{conn.from}</Tag>
                              <span style={{ color: '#d1d5db' }}>→</span>
                              <Tag color="purple" style={{ margin: 0 }}>{conn.to}</Tag>
                              {conn.condition && <Text type="secondary" style={{ fontSize: 11 }}>({conn.condition})</Text>}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </Card>

                  {/* Detailed agent cards with skills, MCPs, KBs */}
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 16, marginBottom: 16 }}>
                    {(proposal.architecture?.agents ?? []).map((agent: any, idx: number) => {
                      const colors = ['#1B65F1', '#6366F1', '#22C55E', '#F59E0B', '#EF4444', '#06B6D4', '#8B5CF6', '#EC4899'];
                      const c = colors[idx % colors.length];
                      return (
                        <Card key={idx} size="small" style={{ borderTop: `3px solid ${c}` }}
                          title={<Space><RobotOutlined style={{ color: c }} /><span>{agent.name}</span></Space>}>
                          <div style={{ fontSize: 12, color: '#6b7280', marginBottom: 8 }}>{agent.role}</div>
                          {agent.model && <div style={{ marginBottom: 8 }}><Text type="secondary" style={{ fontSize: 11 }}>Model: </Text><Tag style={{ fontSize: 11 }}>{agent.model}</Tag></div>}
                          {agent.skills?.length > 0 && (
                            <div style={{ marginBottom: 8 }}>
                              <Text type="secondary" style={{ fontSize: 11, display: 'block', marginBottom: 4 }}>Skills</Text>
                              {agent.skills.map((s: string, si: number) => <Tag key={si} color="blue" style={{ fontSize: 11, marginBottom: 2 }}>{s}</Tag>)}
                            </div>
                          )}
                          {agent.mcp_servers?.length > 0 && (
                            <div style={{ marginBottom: 8 }}>
                              <Text type="secondary" style={{ fontSize: 11, display: 'block', marginBottom: 4 }}>MCP Servers</Text>
                              {agent.mcp_servers.map((m: string, mi: number) => <Tag key={mi} color="purple" style={{ fontSize: 11, marginBottom: 2 }}>{m}</Tag>)}
                            </div>
                          )}
                          {agent.knowledge_bases?.length > 0 && (
                            <div>
                              <Text type="secondary" style={{ fontSize: 11, display: 'block', marginBottom: 4 }}>Knowledge Bases</Text>
                              {agent.knowledge_bases.map((kb: string, ki: number) => <Tag key={ki} color="orange" style={{ fontSize: 11, marginBottom: 2 }}>{kb}</Tag>)}
                            </div>
                          )}
                        </Card>
                      );
                    })}
                  </div>

                  {/* Orchestration plan */}
                  {proposal.orchestration_plan && (
                    <Card title="Orchestration Plan" size="small">
                      <Descriptions column={2} size="small">
                        {proposal.orchestration_plan.entry_point && <Descriptions.Item label="Entry Point"><Tag color="green">{proposal.orchestration_plan.entry_point}</Tag></Descriptions.Item>}
                        {proposal.orchestration_plan.max_iterations && <Descriptions.Item label="Max Iterations">{proposal.orchestration_plan.max_iterations}</Descriptions.Item>}
                      </Descriptions>
                      {proposal.orchestration_plan.flow?.length > 0 && (
                        <div style={{ marginTop: 8 }}>
                          {proposal.orchestration_plan.flow.map((step: any, i: number) => (
                            <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6, fontSize: 12 }}>
                              <Tag color="blue">{step.from}</Tag><span>→</span><Tag color="purple">{step.to}</Tag>
                              {step.condition && <Text type="secondary" style={{ fontSize: 11 }}>{step.condition}</Text>}
                            </div>
                          ))}
                        </div>
                      )}
                    </Card>
                  )}
                </div>
              )}
            </div>
          ),
        },
        {
          // Chat with a *deployed* runtime in this workspace. Distinct
          // from the "Expert Agent" tab above (which chats with the
          // pre-deploy proposal generator). Surfaces the deployment
          // selector + delete here so the user can jump straight from
          // a just-finished deploy to invoking it.
          key: 'chat-deployed',
          label: <span><MessageOutlined style={{ marginRight: 4 }} />Chat with Deployment</span>,
          children: (
            <div style={{ overflowY: 'auto', height: 'calc(100vh - 160px)', paddingRight: 8 }}>
              <WorkspaceChatPage />
            </div>
          ),
        },
      ]} />

      <Modal title="Assign MOB" open={assignModalOpen} onOk={handleAssignMob} onCancel={() => setAssignModalOpen(false)} confirmLoading={assignMob.isPending}>
        <Select placeholder="Select a team" value={selectedMobId || undefined} onChange={setSelectedMobId} style={{ width: '100%' }}
          options={availableMobs.map((m) => ({ label: `${m.name} (${m.topology_type})`, value: m.id }))} />
      </Modal>
      <Modal title="Assign Knowledge Base" open={kbModalOpen} onOk={handleAssignKB} onCancel={() => { setKbModalOpen(false); setSelectedKbId(''); }} confirmLoading={assignKB.isPending}>
        <Select placeholder="Select a knowledge base" value={selectedKbId || undefined} onChange={setSelectedKbId} style={{ width: '100%' }} showSearch
          filterOption={(input, option) => { const kb = (kbCatalog?.items ?? []).find((k) => k.resource_id === option?.value); return kb?.resource_name?.toLowerCase().includes(input.toLowerCase()) ?? false; }}
          notFoundContent="No knowledge bases available"
          options={(() => { const allKbs = (kbCatalog?.items ?? []).filter((k) => k.dept_enabled); const ids = new Set(workspace?.knowledge_base_ids ?? []); return allKbs.filter((k) => !ids.has(k.resource_id)).map((k) => ({ label: <span><span style={{ fontWeight: 500 }}>{k.resource_name}</span>{k.description && <span style={{ color: '#9ca3af', fontSize: 12, marginLeft: 8 }}>{k.description}</span>}</span>, value: k.resource_id })); })()} />
      </Modal>
      <Modal title="Assign Data Source" open={dsModalOpen}
        onOk={async () => {
          if (!selectedDsId || !workspace) return;
          await bindDsToWs.mutateAsync({ dsId: selectedDsId, workspaceId: workspace.id });
          message.success('Data source assigned');
          setDsModalOpen(false);
          setSelectedDsId('');
        }}
        onCancel={() => { setDsModalOpen(false); setSelectedDsId(''); }}
        confirmLoading={bindDsToWs.isPending}
      >
        <Select placeholder="Select a data source" value={selectedDsId || undefined} onChange={setSelectedDsId} style={{ width: '100%' }} showSearch
          filterOption={(input, option) => (option?.label as string)?.toLowerCase().includes(input.toLowerCase()) ?? false}
          notFoundContent="No data sources available"
          options={(() => {
            const assigned = new Set((allDataSources?.items ?? []).filter((d) => d.workspace_ids.includes(workspace?.id ?? '')).map((d) => d.id));
            return (allDataSources?.items ?? []).filter((d) => !assigned.has(d.id)).map((d) => ({
              label: `${d.name} (${d.source_type.replace(/_/g, ' ')})`,
              value: d.id,
            }));
          })()}
        />
      </Modal>

      {/* Checkpoint Drawer */}
      <Drawer
        title="Checkpoints"
        placement="right"
        width={400}
        open={checkpointDrawerOpen}
        onClose={() => setCheckpointDrawerOpen(false)}
        extra={
          <Button
            type="primary"
            size="small"
            icon={<PlusOutlined />}
            disabled={!sessionId}
            loading={createCheckpoint.isPending}
            onClick={() => createCheckpoint.mutate(
              { sessionId, is_rollback_point: true },
              { onSuccess: () => message.success('Checkpoint created') },
            )}
          >
            Create Checkpoint
          </Button>
        }
      >
        {!sessionId ? (
          <Text type="secondary">Start a session to create checkpoints.</Text>
        ) : checkpoints.length === 0 ? (
          <Text type="secondary">No checkpoints yet. Create one to save your progress.</Text>
        ) : (
          <List
            dataSource={checkpoints}
            renderItem={(cp: any) => (
              <List.Item
                actions={[
                  <Popconfirm
                    key="rollback"
                    title="Rollback to this checkpoint?"
                    description="This will revert the session state to this checkpoint."
                    onConfirm={() => rollback.mutate(
                      { sessionId, checkpointId: cp.id },
                      {
                        onSuccess: (data: any) => {
                          message.success('Rolled back successfully');
                          if (data?.messages) setChatMessages(data.messages);
                        },
                      },
                    )}
                  >
                    <Button size="small" icon={<RollbackOutlined />} loading={rollback.isPending}>
                      Rollback
                    </Button>
                  </Popconfirm>,
                ]}
              >
                <List.Item.Meta
                  avatar={
                    cp.is_rollback_point
                      ? <StarFilled style={{ fontSize: 18, color: '#faad14', marginTop: 4 }} />
                      : <StarOutlined style={{ fontSize: 18, color: '#d9d9d9', marginTop: 4 }} />
                  }
                  title={
                    <Space>
                      <Text strong>Step {cp.step_number ?? '—'}</Text>
                      {cp.is_rollback_point && <Tag color="gold" style={{ fontSize: 11 }}>Rollback Point</Tag>}
                    </Space>
                  }
                  description={
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {cp.created_at ? new Date(cp.created_at).toLocaleString() : '—'}
                    </Text>
                  }
                />
              </List.Item>
            )}
          />
        )}
      </Drawer>
    </div>
  );
}

export default WorkspaceDetailPage;
