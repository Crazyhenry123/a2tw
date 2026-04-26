import React, { useState, useRef, useEffect, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  Card, Input, Button, Typography, Divider, Descriptions, Spin, message, Avatar, Space, Tag,
} from 'antd';
import {
  SendOutlined, CheckCircleOutlined, RocketOutlined, RobotOutlined, UserOutlined, LoadingOutlined,
  EditOutlined, ToolOutlined, BookOutlined, SafetyOutlined, DatabaseOutlined, ApiOutlined,
} from '@ant-design/icons';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  useCreateSession, useSession, useSendMessage,
  useProposal, useConfirmProposal, useTriggerBuild,
  useAgentContext,
} from '@a2tw/api-client';
import { getBaseUrl, getAuthUserId } from '@a2tw/api-client';
import { PageHeader } from '@a2tw/design-system';

const { Text, Title } = Typography;
const { TextArea } = Input;

interface ChatMessage {
  role: string;
  content: string;
  timestamp: string;
}

// -- Markdown styles for assistant messages --
const markdownComponents = {
  h1: ({ children, ...props }: any) => <h3 style={{ margin: '16px 0 8px', fontSize: 16, fontWeight: 600 }} {...props}>{children}</h3>,
  h2: ({ children, ...props }: any) => <h4 style={{ margin: '14px 0 6px', fontSize: 15, fontWeight: 600 }} {...props}>{children}</h4>,
  h3: ({ children, ...props }: any) => <h4 style={{ margin: '12px 0 4px', fontSize: 14, fontWeight: 600 }} {...props}>{children}</h4>,
  p: ({ children, ...props }: any) => <p style={{ margin: '6px 0', lineHeight: 1.6 }} {...props}>{children}</p>,
  ul: ({ children, ...props }: any) => <ul style={{ margin: '4px 0', paddingLeft: 20 }} {...props}>{children}</ul>,
  ol: ({ children, ...props }: any) => <ol style={{ margin: '4px 0', paddingLeft: 20 }} {...props}>{children}</ol>,
  li: ({ children, ...props }: any) => <li style={{ marginBottom: 4, lineHeight: 1.5 }} {...props}>{children}</li>,
  code: ({ inline, children, ...props }: any) =>
    inline
      ? <code style={{ background: 'var(--ant-color-fill-tertiary)', padding: '1px 6px', borderRadius: 4, fontSize: 13, fontFamily: "'JetBrains Mono', 'Fira Code', monospace" }} {...props}>{children}</code>
      : <pre style={{ background: 'var(--ant-color-fill-secondary)', padding: 12, borderRadius: 8, overflow: 'auto', fontSize: 13, lineHeight: 1.5, fontFamily: "'JetBrains Mono', 'Fira Code', monospace", margin: '8px 0' }}><code {...props}>{children}</code></pre>,
  blockquote: ({ children, ...props }: any) => <blockquote style={{ borderLeft: '3px solid var(--ant-color-primary)', paddingLeft: 12, margin: '8px 0', color: 'var(--ant-color-text-secondary)' }} {...props}>{children}</blockquote>,
  hr: () => <Divider style={{ margin: '12px 0' }} />,
  strong: ({ children, ...props }: any) => <strong style={{ fontWeight: 600 }} {...props}>{children}</strong>,
  table: ({ children, ...props }: any) => <table style={{ borderCollapse: 'collapse', width: '100%', margin: '8px 0', fontSize: 13 }} {...props}>{children}</table>,
  th: ({ children, ...props }: any) => <th style={{ border: '1px solid var(--ant-color-border)', padding: '6px 10px', background: 'var(--ant-color-fill-quaternary)', fontWeight: 600, textAlign: 'left' }} {...props}>{children}</th>,
  td: ({ children, ...props }: any) => <td style={{ border: '1px solid var(--ant-color-border)', padding: '6px 10px' }} {...props}>{children}</td>,
};

// -- Chat bubble component --
function ChatBubble({ msg }: { msg: ChatMessage }) {
  const isUser = msg.role === 'user';

  return (
    <div style={{ display: 'flex', gap: 10, marginBottom: 16, flexDirection: isUser ? 'row-reverse' : 'row', alignItems: 'flex-start' }}>
      <Avatar
        size={32}
        icon={isUser ? <UserOutlined /> : <RobotOutlined />}
        style={{
          backgroundColor: isUser ? '#1B65F1' : '#6366F1',
          flexShrink: 0,
          marginTop: 2,
        }}
      />
      <div
        style={{
          maxWidth: '80%',
          padding: isUser ? '10px 16px' : '12px 18px',
          borderRadius: isUser ? '16px 16px 4px 16px' : '16px 16px 16px 4px',
          background: isUser ? '#1B65F1' : 'var(--ant-color-bg-container)',
          color: isUser ? '#fff' : 'var(--ant-color-text)',
          border: isUser ? 'none' : '1px solid var(--ant-color-border)',
          boxShadow: '0 1px 3px rgba(0,0,0,0.06)',
        }}
      >
        {isUser ? (
          <div style={{ lineHeight: 1.6, whiteSpace: 'pre-wrap' }}>{msg.content}</div>
        ) : (
          <div className="assistant-message" style={{ lineHeight: 1.6 }}>
            <Markdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
              {msg.content}
            </Markdown>
          </div>
        )}
        <div style={{ marginTop: 6, textAlign: isUser ? 'right' : 'left' }}>
          <Text style={{ fontSize: 11, color: isUser ? 'rgba(255,255,255,0.6)' : 'var(--ant-color-text-quaternary)' }}>
            {new Date(msg.timestamp).toLocaleTimeString()}
          </Text>
        </div>
      </div>
    </div>
  );
}

// -- Streaming bubble for in-progress responses --
function StreamingBubble({ text }: { text: string }) {
  return (
    <div style={{ display: 'flex', gap: 10, marginBottom: 16, alignItems: 'flex-start' }}>
      <Avatar size={32} icon={<RobotOutlined />} style={{ backgroundColor: '#6366F1', flexShrink: 0, marginTop: 2 }} />
      <div style={{
        maxWidth: '80%', padding: '12px 18px', borderRadius: '16px 16px 16px 4px',
        background: 'var(--ant-color-bg-container)', border: '1px solid var(--ant-color-border)',
        boxShadow: '0 1px 3px rgba(0,0,0,0.06)',
      }}>
        {text ? (
          <div className="assistant-message" style={{ lineHeight: 1.6 }}>
            <Markdown remarkPlugins={[remarkGfm]} components={markdownComponents}>{text}</Markdown>
          </div>
        ) : (
          <Space><LoadingOutlined spin /> <Text type="secondary">Expert Agent is thinking...</Text></Space>
        )}
      </div>
    </div>
  );
}


// -- Agent Context sidebar card --
// Surfaces the resources the Expert Agent can see/use in this workspace so
// users know what to expect before/during chat. Each row collapses to a
// short inline list with a count; we avoid nested accordions because the
// whole sidebar already scrolls inside the right column.
function AgentContextCard({ loading, ctx }: { loading: boolean; ctx: any }) {
  const groups: Array<{
    key: string;
    title: string;
    icon: React.ReactNode;
    items: Array<{ id?: string; name?: string; [k: string]: any }>;
    renderName?: (item: any) => string;
  }> = [
    {
      key: 'skills',
      title: 'Skills',
      icon: <ToolOutlined style={{ color: '#1677ff' }} />,
      items: ctx?.bound_skills ?? [],
    },
    {
      key: 'mcps',
      title: 'MCP Servers',
      icon: <ApiOutlined style={{ color: '#9254de' }} />,
      items: ctx?.mcp_servers ?? [],
    },
    {
      key: 'kbs',
      title: 'Knowledge Bases',
      icon: <BookOutlined style={{ color: '#13c2c2' }} />,
      items: ctx?.knowledge_bases ?? [],
    },
    {
      key: 'datasources',
      title: 'Data Sources',
      icon: <DatabaseOutlined style={{ color: '#52c41a' }} />,
      items: ctx?.data_sources ?? [],
      renderName: (d: any) => `${d.name} (${d.source_type})`,
    },
    {
      key: 'guardrails',
      title: 'Guardrails',
      icon: <SafetyOutlined style={{ color: '#ff4d4f' }} />,
      items: ctx?.guardrails ?? [],
      renderName: (g: any) => (g.is_mandatory ? `${g.name} • mandatory` : g.name),
    },
  ];

  return (
    <Card
      size="small"
      title={
        <Space size={8}>
          <RobotOutlined style={{ color: '#6366F1' }} />
          <span>Agent Context</span>
        </Space>
      }
      extra={
        ctx ? (
          <Text type="secondary" style={{ fontSize: 12 }}>
            {(ctx.mobs ?? []).length} MOB{(ctx.mobs ?? []).length === 1 ? '' : 's'} ·{' '}
            {(ctx.agents ?? []).length} agent{(ctx.agents ?? []).length === 1 ? '' : 's'}
          </Text>
        ) : null
      }
    >
      {loading ? (
        <div style={{ textAlign: 'center', padding: 12 }}>
          <Spin size="small" />
        </div>
      ) : !ctx ? (
        <Text type="secondary" style={{ fontSize: 12 }}>
          Agent context unavailable.
        </Text>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {groups.map((g) => (
            <div key={g.key}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 6 }}>
                {g.icon}
                <Text strong style={{ fontSize: 13 }}>
                  {g.title}
                </Text>
                <Tag style={{ marginLeft: 'auto', fontSize: 11 }}>{g.items.length}</Tag>
              </div>
              {g.items.length === 0 ? (
                <Text type="secondary" style={{ fontSize: 12, paddingLeft: 20 }}>
                  None
                </Text>
              ) : (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, paddingLeft: 20 }}>
                  {g.items.slice(0, 8).map((it, i) => (
                    <Tag key={it.id ?? i} style={{ fontSize: 11, marginRight: 0 }}>
                      {g.renderName ? g.renderName(it) : it.name ?? it.id}
                    </Tag>
                  ))}
                  {g.items.length > 8 && (
                    <Tag style={{ fontSize: 11, marginRight: 0 }}>+{g.items.length - 8} more</Tag>
                  )}
                </div>
              )}
            </div>
          ))}
          {ctx.aws_resources_count > 0 && (
            <div style={{ fontSize: 12, color: 'var(--ant-color-text-secondary)' }}>
              <DatabaseOutlined /> {ctx.aws_resources_count} AWS resources discovered
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

function StudioPage() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const navigate = useNavigate();

  const createSession = useCreateSession();
  const sendMessage = useSendMessage();
  const confirmProposal = useConfirmProposal();
  const triggerBuild = useTriggerBuild();

  const [sessionId, setSessionId] = useState<string>('');
  const [inputValue, setInputValue] = useState('');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamingText, setStreamingText] = useState('');

  const { data: session } = useSession(sessionId);
  const proposalId = session?.proposal_id ?? '';
  const { data: proposal, refetch: refetchProposal } = useProposal(proposalId);
  const { data: agentContext, isLoading: ctxLoading } = useAgentContext(workspaceId);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const chatContainerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages.length, streamingText]);

  // SSE streaming for follow-up messages
  const streamResponse = useCallback(async (sid: string, content: string) => {
    setIsStreaming(true);
    setStreamingText('');
    let fullText = '';

    try {
      const baseUrl = getBaseUrl().replace(/\/$/, '');
      const userId = getAuthUserId() || '';

      const response = await fetch(`${baseUrl}/api/v1/sessions/${sid}/stream`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Dev-User-Id': userId,
        },
        body: JSON.stringify({ content }),
      });

      if (!response.ok || !response.body) {
        throw new Error(`Stream failed: ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            try {
              const data = JSON.parse(line.slice(6));
              if (typeof data === 'string') {
                fullText += data;
                setStreamingText(fullText);
              }
            } catch { /* skip non-JSON lines */ }
          } else if (line.startsWith('event: proposal')) {
            // Proposal generated — refetch
            refetchProposal();
          }
        }
      }
    } catch (e) {
      // Fallback to sync if streaming fails
      try {
        const updated = await sendMessage.mutateAsync({ sessionId: sid, content });
        if (updated?.messages?.length) {
          setMessages(updated.messages);
          setIsStreaming(false);
          setStreamingText('');
          return;
        }
      } catch {
        fullText = 'Failed to get a response. Please try again.';
      }
    }

    // Add the full assistant response to messages
    if (fullText) {
      const assistantMsg: ChatMessage = {
        role: 'assistant',
        content: fullText,
        timestamp: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, assistantMsg]);
    }
    setIsStreaming(false);
    setStreamingText('');
  }, [sendMessage, refetchProposal]);

  const handleSend = async () => {
    const content = inputValue.trim();
    if (!content || isStreaming) return;
    setInputValue('');

    const userMsg: ChatMessage = { role: 'user', content, timestamp: new Date().toISOString() };
    setMessages((prev) => [...prev, userMsg]);

    if (!sessionId) {
      // First message — create empty session to get ID, then stream the message
      try {
        const newSession = await createSession.mutateAsync({
          workspace_id: workspaceId!,
          initial_message: '', // Don't send message here — we'll stream it
        });
        setSessionId(newSession.id);
        // Now stream the actual message
        await streamResponse(newSession.id, content);
      } catch {
        message.error('Failed to start session');
      }
    } else {
      // Follow-up message — use SSE streaming
      await streamResponse(sessionId, content);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleConfirm = async () => {
    if (!proposalId) return;
    try {
      await confirmProposal.mutateAsync(proposalId);
      message.success('Proposal confirmed');
    } catch {
      message.error('Failed to confirm proposal');
    }
  };

  const handleBuild = async () => {
    if (!proposalId || !workspaceId) return;
    try {
      await triggerBuild.mutateAsync({ proposal_id: proposalId, workspace_id: workspaceId });
      message.success('Build triggered');
    } catch {
      message.error('Failed to trigger build');
    }
  };

  const isBusy = createSession.isPending || isStreaming;

  return (
    <div>
      <PageHeader
        title="Generation Studio"
        subtitle="Design your multi-agent system with the Expert Agent"
        breadcrumbs={[
          { title: 'Home', href: '/' },
          { title: 'Workspaces', href: '/workspaces' },
          { title: 'Studio' },
        ]}
      />

      <div style={{ display: 'flex', gap: 16, height: 'calc(100vh - 200px)' }}>
        {/* Left Panel: Chat */}
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0 }}>
          <Card
            style={{ flex: 1, display: 'flex', flexDirection: 'column' }}
            styles={{ body: { flex: 1, display: 'flex', flexDirection: 'column', padding: 0, overflow: 'hidden' } }}
          >
            {/* Messages area */}
            <div ref={chatContainerRef} style={{ flex: 1, overflowY: 'auto', padding: '16px 20px' }}>
              {messages.length === 0 && !isStreaming ? (
                <div style={{ textAlign: 'center', paddingTop: 80 }}>
                  <div style={{
                    width: 72, height: 72, borderRadius: 20,
                    background: 'linear-gradient(135deg, #1B65F1, #6366F1)',
                    display: 'inline-flex', alignItems: 'center', justifyContent: 'center', marginBottom: 20,
                  }}>
                    <RobotOutlined style={{ fontSize: 36, color: '#fff' }} />
                  </div>
                  <Title level={4} style={{ margin: '0 0 8px' }}>Expert Agent</Title>
                  <Text type="secondary" style={{ maxWidth: 400, display: 'inline-block' }}>
                    Describe the multi-agent system you want to build. I'll analyze your workspace resources
                    and design an architecture proposal.
                  </Text>
                  <div style={{ marginTop: 24, display: 'flex', gap: 8, justifyContent: 'center', flexWrap: 'wrap' }}>
                    {[
                      'Analyze CSV sales data and generate reports',
                      'Build a customer support triage system',
                      'Create a code review pipeline',
                    ].map((suggestion) => (
                      <Tag
                        key={suggestion}
                        style={{ cursor: 'pointer', padding: '6px 12px', borderRadius: 16, fontSize: 13 }}
                        onClick={() => { setInputValue(suggestion); }}
                      >
                        {suggestion}
                      </Tag>
                    ))}
                  </div>
                </div>
              ) : (
                <>
                  {messages.map((msg, i) => (
                    <ChatBubble key={i} msg={msg} />
                  ))}
                  {isStreaming && <StreamingBubble text={streamingText} />}
                </>
              )}
              <div ref={messagesEndRef} />
            </div>

            {/* Input area */}
            <div style={{ borderTop: '1px solid var(--ant-color-border)', padding: 16 }}>
              <div style={{ display: 'flex', gap: 8 }}>
                <TextArea
                  placeholder="Describe your multi-agent system..."
                  value={inputValue}
                  onChange={(e) => setInputValue(e.target.value)}
                  onKeyDown={handleKeyDown}
                  autoSize={{ minRows: 1, maxRows: 4 }}
                  style={{ flex: 1, borderRadius: 20, paddingLeft: 16 }}
                  disabled={isStreaming}
                />
                <Button
                  type="primary"
                  shape="circle"
                  icon={isBusy ? <LoadingOutlined spin /> : <SendOutlined />}
                  onClick={handleSend}
                  disabled={!inputValue.trim() || isBusy}
                  style={{ width: 40, height: 40, flexShrink: 0, alignSelf: 'flex-end' }}
                />
              </div>
            </div>
          </Card>
        </div>

        {/* Right Panel: Agent Context + Proposal */}
        <div style={{ width: 380, flexShrink: 0, display: 'flex', flexDirection: 'column', gap: 12, overflowY: 'auto' }}>
          <AgentContextCard loading={ctxLoading} ctx={agentContext} />

        <Card
          title={<Space><RocketOutlined />Proposal</Space>}
          styles={{ body: { overflowY: 'auto', maxHeight: 'calc(100vh - 300px)' } }}
        >
          {!proposalId ? (
            <div style={{ textAlign: 'center', padding: 32 }}>
              <RocketOutlined style={{ fontSize: 32, color: 'var(--ant-color-text-quaternary)', marginBottom: 12 }} />
              <br />
              <Text type="secondary">
                No proposal yet. Continue the conversation until the Expert Agent generates a system design.
              </Text>
            </div>
          ) : !proposal ? (
            <div style={{ textAlign: 'center', padding: 32 }}><Spin /></div>
          ) : (
            <div>
              <Descriptions column={1} size="small" bordered>
                <Descriptions.Item label="System Type">
                  <Tag color="blue">{proposal.system_type}</Tag>
                </Descriptions.Item>
                <Descriptions.Item label="Status">
                  <Tag color={proposal.status === 'confirmed' ? 'green' : 'default'}>{proposal.status}</Tag>
                </Descriptions.Item>
                <Descriptions.Item label="Version">v{proposal.version}</Descriptions.Item>
              </Descriptions>

              <Divider orientation="left" style={{ fontSize: 13 }}>Architecture</Divider>
              <div style={{ marginBottom: 8 }}>
                <Text type="secondary">Pattern: </Text>
                <Tag>{proposal.architecture?.pattern || 'N/A'}</Tag>
              </div>
              <div style={{ marginBottom: 8 }}>
                <Text type="secondary">Agents: </Text>
                <Text strong>{proposal.architecture?.agents?.length ?? 0}</Text>
              </div>
              {proposal.architecture?.agents?.map((a: any, i: number) => (
                <Tag key={i} style={{ marginBottom: 4 }}>{a.name} ({a.role})</Tag>
              ))}

              {proposal.resource_estimate && (
                <>
                  <Divider orientation="left" style={{ fontSize: 13 }}>Estimate</Divider>
                  <Descriptions column={1} size="small">
                    {Object.entries(proposal.resource_estimate).map(([key, value]) => (
                      <Descriptions.Item key={key} label={key.replace(/_/g, ' ')}>
                        {typeof value === 'number' && key.includes('cost') ? `$${value.toFixed(2)}` : String(value)}
                      </Descriptions.Item>
                    ))}
                  </Descriptions>
                </>
              )}

              <Divider />

              <Button
                icon={<EditOutlined />}
                block
                style={{ marginBottom: 8 }}
                onClick={() => navigate(`/workspaces/${workspaceId}/proposals/${proposalId}/edit`)}
                data-testid="studio-edit-proposal"
              >
                Edit Proposal
              </Button>
              {proposal.status !== 'confirmed' ? (
                <Button type="primary" icon={<CheckCircleOutlined />} onClick={handleConfirm}
                  loading={confirmProposal.isPending} block>
                  Confirm Proposal
                </Button>
              ) : (
                <Button type="primary" icon={<RocketOutlined />} onClick={handleBuild}
                  loading={triggerBuild.isPending} block
                  style={{ background: '#52c41a', borderColor: '#52c41a' }}>
                  Deploy to AgentCore
                </Button>
              )}
            </div>
          )}
        </Card>
        </div>
      </div>
    </div>
  );
}

export default StudioPage;
