import React, { useState } from 'react';
import { Card, Table, Tag, Progress, Button, Popconfirm, Space, Typography, Tabs, message } from 'antd';
import { DeleteOutlined, ClearOutlined, GlobalOutlined, TeamOutlined, RobotOutlined, ArrowUpOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import { useMemories, useDeleteMemory, useClearMemories, usePromoteMemory } from '@a2tw/api-client';

const { Text } = Typography;

const CATEGORY_COLORS: Record<string, string> = {
  session_summary: 'blue',
  design_decision: 'purple',
  preference: 'green',
  fact: 'cyan',
  pattern: 'orange',
  resource_note: 'default',
  iteration_note: 'magenta',
  mob_knowledge: 'geekblue',
};

function MemoryPage() {
  const [activeTab, setActiveTab] = useState('agent');

  // Fetch all three scopes
  const { data: globalData, isLoading: globalLoading } = useMemories('global');
  const { data: workspaceData, isLoading: workspaceLoading } = useMemories('workspace');
  const deleteMemory = useDeleteMemory();
  const clearMemories = useClearMemories();
  const promoteMemory = usePromoteMemory();

  // Derive memories for each tab
  const globalMemories = globalData?.memories ?? [];
  const allWorkspaceMemories = workspaceData?.memories ?? [];

  // Agent memories: workspace-scoped, excluding mob_knowledge
  const agentMemories = allWorkspaceMemories.filter((m: any) => m.category !== 'mob_knowledge');
  // Team design notes: mob_knowledge category — purpose, constraints, learnings per MOB
  const teamMemories = allWorkspaceMemories.filter((m: any) => m.category === 'mob_knowledge');
  // System memories: global scope (no workspace)
  const systemMemories = globalMemories;

  const globalUsage = globalData?.usage ?? { used_bytes: 0, limit_bytes: 100 * 1024 * 1024, used_tokens: 0, memory_count: 0, used_display: '0 B', limit_display: '100.0 MB', usage_percent: 0 };
  const wsUsage = workspaceData?.usage ?? { used_bytes: 0, limit_bytes: 100 * 1024 * 1024, used_tokens: 0, memory_count: 0, used_display: '0 B', limit_display: '100.0 MB', usage_percent: 0 };

  const makeColumns = (showPromote: boolean) => [
    {
      title: 'Category', dataIndex: 'category', key: 'category', width: 140,
      render: (v: string) => <Tag color={CATEGORY_COLORS[v] || 'default'}>{v.replace(/_/g, ' ')}</Tag>,
      filters: Object.keys(CATEGORY_COLORS).map((k) => ({ text: k.replace(/_/g, ' '), value: k })),
      onFilter: (value: any, record: any) => record.category === value,
    },
    {
      title: 'Content', dataIndex: 'content', key: 'content',
      render: (v: string) => <Text style={{ fontSize: 13 }}>{v}</Text>,
    },
    {
      title: 'Relevance', dataIndex: 'relevance_score', key: 'relevance', width: 120, align: 'center' as const,
      render: (v: number) => <Progress percent={Math.round((v ?? 0) * 100)} size="small" steps={5} />,
      sorter: (a: any, b: any) => (a.relevance_score ?? 0) - (b.relevance_score ?? 0),
    },
    {
      title: 'Tokens', dataIndex: 'token_count', key: 'tokens', width: 80, align: 'right' as const,
      render: (v: number) => (v ?? 0).toLocaleString(),
    },
    {
      title: 'Last Accessed', dataIndex: 'last_accessed_at', key: 'last_accessed', width: 120,
      render: (v: string) => v ? new Date(v).toLocaleDateString() : '-',
      sorter: (a: any, b: any) => new Date(a.last_accessed_at || 0).getTime() - new Date(b.last_accessed_at || 0).getTime(),
    },
    {
      title: '', key: 'actions', width: showPromote ? 90 : 50,
      render: (_: any, record: any) => (
        <Space size={2}>
          {showPromote && (
            <Popconfirm title="Promote this memory to System (global)?" onConfirm={() => promoteMemory.mutate(record.id, { onSuccess: () => message.success('Promoted to system memory') })}>
              <Button type="text" size="small" icon={<ArrowUpOutlined />} title="Promote to System" />
            </Popconfirm>
          )}
          <Popconfirm title="Delete this memory?" onConfirm={() => deleteMemory.mutate(record.id, { onSuccess: () => message.success('Deleted') })}>
            <Button type="text" danger size="small" icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const renderUsageBar = (usage: typeof globalUsage) => {
    const usagePercent = usage.usage_percent ?? 0;
    return (
      <Card size="small" style={{ marginBottom: 16 }}>
        <Space size={24}>
          <div>
            <Text type="secondary">Storage Usage</Text>
            <Progress
              percent={usagePercent}
              style={{ width: 200 }}
              status={usagePercent > 90 ? 'exception' : 'active'}
              format={() => `${usage.used_display} / ${usage.limit_display}`}
            />
          </div>
          <div>
            <Text type="secondary">Memories</Text>
            <div><Text strong>{usage.memory_count}</Text></div>
          </div>
        </Space>
      </Card>
    );
  };

  return (
    <div>
      <PageHeader
        title="Memory"
        subtitle="Design context: agent memories, team design notes, and cross-workspace knowledge"
        extra={
          <Popconfirm
            title={`Clear all ${activeTab === 'system' ? 'global' : activeTab} memories?`}
            onConfirm={() => {
              const scope = activeTab === 'system' ? 'global' : 'workspace';
              clearMemories.mutate({ scope }, { onSuccess: () => message.success('Cleared') });
            }}
          >
            <Button danger icon={<ClearOutlined />}>Clear All</Button>
          </Popconfirm>
        }
      />

      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        items={[
          {
            key: 'agent',
            label: (
              <span>
                <RobotOutlined style={{ marginRight: 4 }} />
                Agent Memories
                <Tag style={{ marginLeft: 6, fontSize: 11 }}>{agentMemories.length}</Tag>
              </span>
            ),
            children: (
              <>
                {renderUsageBar(wsUsage)}
                <Table
                  columns={makeColumns(true)}
                  dataSource={agentMemories}
                  rowKey="id"
                  loading={workspaceLoading}
                  size="small"
                  pagination={{ pageSize: 20, showSizeChanger: true }}
                />
              </>
            ),
          },
          {
            key: 'team',
            label: (
              <span>
                <TeamOutlined style={{ marginRight: 4 }} />
                Team Design Notes
                <Tag color="geekblue" style={{ marginLeft: 6, fontSize: 11 }}>{teamMemories.length}</Tag>
              </span>
            ),
            children: (
              <>
                {renderUsageBar(wsUsage)}
                <Table
                  columns={makeColumns(false)}
                  dataSource={teamMemories}
                  rowKey="id"
                  loading={workspaceLoading}
                  size="small"
                  pagination={{ pageSize: 20, showSizeChanger: true }}
                />
              </>
            ),
          },
          {
            key: 'system',
            label: (
              <span>
                <GlobalOutlined style={{ marginRight: 4 }} />
                System Memories
                <Tag color="orange" style={{ marginLeft: 6, fontSize: 11 }}>{systemMemories.length}</Tag>
              </span>
            ),
            children: (
              <>
                {renderUsageBar(globalUsage)}
                <Table
                  columns={makeColumns(false)}
                  dataSource={systemMemories}
                  rowKey="id"
                  loading={globalLoading}
                  size="small"
                  pagination={{ pageSize: 20, showSizeChanger: true }}
                />
              </>
            ),
          },
        ]}
      />
    </div>
  );
}

export default MemoryPage;
