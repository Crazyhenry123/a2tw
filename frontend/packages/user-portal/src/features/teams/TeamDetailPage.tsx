import React, { useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  Button,
  Card,
  Collapse,
  Descriptions,
  Drawer,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Progress,
  Select,
  Space,
  Spin,
  Table,
  Tabs,
  Tag,
  Timeline,
  Typography,
  message,
} from 'antd';
import { CaretRightOutlined, DeleteOutlined, PlusOutlined, PlayCircleOutlined, StopOutlined, EyeOutlined, EditOutlined } from '@ant-design/icons';
import { useMob, useUpdateMob, useDeleteMob, useAddMobMember, useRemoveMobMember, useAgents, useAddMobMcpServer, useRemoveMobMcpServer, useExecuteMob, useMobExecutions, useMobExecution, useCancelExecution, apiClient } from '@a2tw/api-client';
import { useQuery } from '@tanstack/react-query';
import { PageHeader, StatusBadge } from '@a2tw/design-system';

const { Text } = Typography;

interface CatalogItem {
  catalog_id: string;
  resource_type: string;
  resource_id: string;
  resource_name: string;
  description: string;
  dept_enabled: boolean;
}

function TeamDetailPage() {
  const { mobId } = useParams<{ mobId: string }>();
  const navigate = useNavigate();
  const { data: mob, isLoading } = useMob(mobId!);
  const updateMob = useUpdateMob();
  const deleteMob = useDeleteMob();
  const addMember = useAddMobMember();
  const removeMember = useRemoveMobMember();
  const { data: agentsData } = useAgents();

  // Fetch department-enabled MCP servers from user resource catalog
  const { data: mcpCatalog } = useQuery({
    queryKey: ['user', 'resource-catalog', 'mcp_server'],
    queryFn: () =>
      apiClient.get<{ items: CatalogItem[] }>('/api/v1/profile/resources/catalog', { params: { resource_type: 'mcp_server' } }).then((r) => r.data),
  });

  const [editingInstructions, setEditingInstructions] = useState(false);
  const [instructionsValue, setInstructionsValue] = useState('');
  const [editingTargetTask, setEditingTargetTask] = useState(false);
  const [targetTaskValue, setTargetTaskValue] = useState('');
  const [editingDescription, setEditingDescription] = useState(false);
  const [descriptionValue, setDescriptionValue] = useState('');
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [selectedAgentId, setSelectedAgentId] = useState<string>('');
  const [roleInMob, setRoleInMob] = useState('');
  const [executionOrder, setExecutionOrder] = useState(0);

  // ── MCP state ──
  const addMcpServer = useAddMobMcpServer();
  const removeMcpServer = useRemoveMobMcpServer();
  const [mcpModalOpen, setMcpModalOpen] = useState(false);
  const [selectedMcpId, setSelectedMcpId] = useState<string>('');

  // ── Execution state ──
  const executeMob = useExecuteMob();
  const cancelExecution = useCancelExecution();
  const { data: executionsData, isLoading: executionsLoading } = useMobExecutions(mobId!);
  const [executeModalOpen, setExecuteModalOpen] = useState(false);
  const [taskInputText, setTaskInputText] = useState('{\n  \n}');
  const [selectedExecutionId, setSelectedExecutionId] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const { data: selectedExecution } = useMobExecution(mobId!, selectedExecutionId ?? '');

  if (isLoading || !mob) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', padding: 64 }}>
        <Spin size="large" />
      </div>
    );
  }

  const agents = agentsData?.items ?? [];
  const memberAgentIds = new Set(mob.members?.map((m) => m.agent_id) ?? []);
  const availableAgents = agents.filter((a) => !memberAgentIds.has(a.id));

  // Available MCP servers: department-enabled ones minus already assigned
  const allMcpServers = (mcpCatalog?.items ?? []).filter((i) => i.dept_enabled);
  const assignedCatalogIds = new Set((mob.mcp_servers ?? []).map((m) => m.catalog_id));
  const availableMcpServers = allMcpServers.filter((m) => !assignedCatalogIds.has(m.catalog_id));

  const handleAddMember = async () => {
    if (!selectedAgentId) {
      message.error('Please select an agent');
      return;
    }
    try {
      await addMember.mutateAsync({
        mobId: mob.id,
        agent_id: selectedAgentId,
        role_in_mob: roleInMob || 'executor',
        execution_order: executionOrder,
      });
      message.success('Member added');
      setAddModalOpen(false);
      setSelectedAgentId('');
      setRoleInMob('');
      setExecutionOrder(0);
    } catch {
      message.error('Failed to add member');
    }
  };

  const handleRemoveMember = async (agentId: string) => {
    try {
      await removeMember.mutateAsync({ mobId: mob.id, agentId });
      message.success('Member removed');
    } catch {
      message.error('Failed to remove member');
    }
  };

  const handleExecute = async () => {
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(taskInputText);
    } catch {
      message.error('Invalid JSON — please fix the task input');
      return;
    }
    try {
      const result = await executeMob.mutateAsync({ mobId: mob.id, task_input: parsed });
      message.success('Execution started');
      setExecuteModalOpen(false);
      setTaskInputText('{\n  \n}');
      // Open the new execution in the drawer
      setSelectedExecutionId(result.execution_id);
      setDrawerOpen(true);
    } catch {
      message.error('Failed to start execution');
    }
  };

  const handleCancelExecution = async (executionId: string) => {
    try {
      await cancelExecution.mutateAsync({ mobId: mob.id, executionId });
      message.success('Execution cancelled');
    } catch {
      message.error('Failed to cancel execution');
    }
  };

  const openExecutionDetail = (executionId: string) => {
    setSelectedExecutionId(executionId);
    setDrawerOpen(true);
  };

  const statusColor = (status: string) => {
    switch (status) {
      case 'running': return 'processing';
      case 'completed': return 'success';
      case 'failed': return 'error';
      case 'cancelled': return 'warning';
      default: return 'default';
    }
  };

  const formatDuration = (startedAt?: string | null, completedAt?: string | null) => {
    if (!startedAt) return '-';
    const start = new Date(startedAt).getTime();
    const end = completedAt ? new Date(completedAt).getTime() : Date.now();
    const ms = end - start;
    if (ms < 1000) return `${ms}ms`;
    if (ms < 60000) return `${(ms / 1000).toFixed(1)}s`;
    return `${(ms / 60000).toFixed(1)}m`;
  };

  const executionColumns = [
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 120,
      render: (status: string) => <Tag color={statusColor(status)}>{status.toUpperCase()}</Tag>,
    },
    {
      title: 'Progress',
      key: 'progress',
      width: 180,
      render: (_: any, record: { steps_completed: number; total_steps: number; status: string }) => (
        <Space>
          <Progress
            percent={record.total_steps > 0 ? Math.round((record.steps_completed / record.total_steps) * 100) : 0}
            size="small"
            style={{ width: 100 }}
            status={record.status === 'failed' ? 'exception' : record.status === 'running' ? 'active' : undefined}
          />
          <Text type="secondary" style={{ fontSize: 12 }}>
            {record.steps_completed}/{record.total_steps}
          </Text>
        </Space>
      ),
    },
    {
      title: 'Started',
      dataIndex: 'started_at',
      key: 'started_at',
      width: 180,
      render: (v: string | null) => v ? new Date(v).toLocaleString() : '-',
    },
    {
      title: 'Duration',
      key: 'duration',
      width: 100,
      render: (_: any, record: { started_at?: string; completed_at?: string }) =>
        formatDuration(record.started_at, record.completed_at),
    },
    {
      title: 'Actions',
      key: 'actions',
      width: 140,
      render: (_: any, record: { id: string; status: string }) => (
        <Space>
          <Button type="link" size="small" icon={<EyeOutlined />} onClick={() => openExecutionDetail(record.id)}>
            Detail
          </Button>
          {record.status === 'running' && (
            <Popconfirm title="Cancel this execution?" onConfirm={() => handleCancelExecution(record.id)}>
              <Button type="link" danger size="small" icon={<StopOutlined />}>Cancel</Button>
            </Popconfirm>
          )}
        </Space>
      ),
    },
  ];

  const memberColumns = [
    {
      title: 'Agent',
      dataIndex: 'agent_id',
      key: 'agent_id',
      render: (agentId: string) => {
        const agent = agents.find((a) => a.id === agentId);
        return agent?.name ?? agentId;
      },
    },
    {
      title: 'Role',
      dataIndex: 'role_in_mob',
      key: 'role_in_mob',
    },
    {
      title: 'Execution Order',
      dataIndex: 'execution_order',
      key: 'execution_order',
    },
    {
      title: 'Actions',
      key: 'actions',
      render: (_: any, record: { agent_id: string }) => (
        <Popconfirm
          title="Remove this member?"
          onConfirm={() => handleRemoveMember(record.agent_id)}
        >
          <Button type="text" danger icon={<DeleteOutlined />} size="small">
            Remove
          </Button>
        </Popconfirm>
      ),
    },
  ];

  return (
    <div>
      <PageHeader
        title={mob.name}
        subtitle={mob.description}
        breadcrumbs={[
          { title: 'Home', href: '/' },
          { title: 'Teams', href: '/teams' },
          { title: mob.name },
        ]}
        extra={
          <Space>
            <StatusBadge status={mob.status} />
            <Popconfirm
              title="Delete this team?"
              description="All members and configurations will be permanently removed."
              onConfirm={async () => {
                await deleteMob.mutateAsync(mob.id);
                message.success('Team deleted');
                navigate('/teams');
              }}
              okText="Delete"
              okButtonProps={{ danger: true }}
            >
              <Button danger size="small" icon={<DeleteOutlined />}>Delete</Button>
            </Popconfirm>
          </Space>
        }
      />

      <Tabs
        defaultActiveKey="config"
        style={{ marginBottom: 24 }}
        items={[
          {
            key: 'config',
            label: 'Configuration',
            children: (
              <>
                <Card title="Overview" style={{ marginBottom: 24 }}>
                  <Descriptions column={{ xs: 1, sm: 2 }}>
                    <Descriptions.Item label="Name">{mob.name}</Descriptions.Item>
                    <Descriptions.Item label="Status">
                      <Select
                        value={mob.status}
                        size="small"
                        style={{ width: 120 }}
                        onChange={async (val) => {
                          try {
                            await updateMob.mutateAsync({ id: mob.id, status: val });
                            message.success(`Status changed to ${val}`);
                          } catch { message.error('Failed to update status'); }
                        }}
                        options={[
                          { value: 'draft', label: 'Draft' },
                          { value: 'ready', label: 'Ready' },
                          { value: 'active', label: 'Active' },
                          { value: 'error', label: 'Error' },
                        ]}
                      />
                    </Descriptions.Item>
                    <Descriptions.Item label="Topology">{mob.topology_type}</Descriptions.Item>
                    <Descriptions.Item label="Target Task">
                      {editingTargetTask ? (
                        <Space direction="vertical" style={{ width: '100%' }}>
                          <Input.TextArea
                            value={targetTaskValue}
                            onChange={(e) => setTargetTaskValue(e.target.value)}
                            rows={3}
                            placeholder="Describe the target task for this team..."
                          />
                          <Space>
                            <Button
                              type="primary"
                              size="small"
                              onClick={async () => {
                                try {
                                  await updateMob.mutateAsync({ id: mob.id, target_task: targetTaskValue.trim() || undefined });
                                  message.success('Target task updated');
                                  setEditingTargetTask(false);
                                } catch { message.error('Failed to update target task'); }
                              }}
                              loading={updateMob.isPending}
                            >
                              Save
                            </Button>
                            <Button size="small" onClick={() => setEditingTargetTask(false)}>Cancel</Button>
                          </Space>
                        </Space>
                      ) : (
                        <Space>
                          <span>{mob.target_task || <Text type="secondary">No target task</Text>}</span>
                          <Button
                            type="link"
                            size="small"
                            icon={<EditOutlined />}
                            onClick={() => { setTargetTaskValue(mob.target_task || ''); setEditingTargetTask(true); }}
                          />
                        </Space>
                      )}
                    </Descriptions.Item>
                    <Descriptions.Item label="Description" span={2}>
                      {editingDescription ? (
                        <Space direction="vertical" style={{ width: '100%' }}>
                          <Input.TextArea
                            value={descriptionValue}
                            onChange={(e) => setDescriptionValue(e.target.value)}
                            rows={3}
                            placeholder="Describe this team..."
                          />
                          <Space>
                            <Button
                              type="primary"
                              size="small"
                              onClick={async () => {
                                try {
                                  await updateMob.mutateAsync({ id: mob.id, description: descriptionValue.trim() || undefined });
                                  message.success('Description updated');
                                  setEditingDescription(false);
                                } catch { message.error('Failed to update description'); }
                              }}
                              loading={updateMob.isPending}
                            >
                              Save
                            </Button>
                            <Button size="small" onClick={() => setEditingDescription(false)}>Cancel</Button>
                          </Space>
                        </Space>
                      ) : (
                        <Space>
                          <span>{mob.description || <Text type="secondary">No description</Text>}</span>
                          <Button
                            type="link"
                            size="small"
                            icon={<EditOutlined />}
                            onClick={() => { setDescriptionValue(mob.description || ''); setEditingDescription(true); }}
                          />
                        </Space>
                      )}
                    </Descriptions.Item>
                    <Descriptions.Item label="Instructions" span={2}>
                      {editingInstructions ? (
                        <Space direction="vertical" style={{ width: '100%' }}>
                          <Input.TextArea
                            value={instructionsValue}
                            onChange={(e) => setInstructionsValue(e.target.value)}
                            rows={4}
                            placeholder="e.g., Agents must pass structured JSON between steps. The reviewer should reject outputs lacking source citations. On failure, retry once then escalate to supervisor."
                          />
                          <Space>
                            <Button
                              type="primary"
                              size="small"
                              onClick={async () => {
                                try {
                                  await updateMob.mutateAsync({ id: mob.id, instructions: instructionsValue.trim() || undefined });
                                  message.success('Instructions updated');
                                  setEditingInstructions(false);
                                } catch { message.error('Failed to update instructions'); }
                              }}
                              loading={updateMob.isPending}
                            >
                              Save
                            </Button>
                            <Button size="small" onClick={() => setEditingInstructions(false)}>Cancel</Button>
                          </Space>
                        </Space>
                      ) : (
                        <Space>
                          <span>{mob.instructions || <Text type="secondary">No instructions</Text>}</span>
                          <Button
                            type="link"
                            size="small"
                            icon={<EditOutlined />}
                            onClick={() => { setInstructionsValue(mob.instructions || ''); setEditingInstructions(true); }}
                          />

                        </Space>
                      )}
                    </Descriptions.Item>
                  </Descriptions>
                </Card>

                <Card
                  title="Members"
                  style={{ marginBottom: 24 }}
                  extra={
                    <Button
                      type="primary"
                      icon={<PlusOutlined />}
                      onClick={() => setAddModalOpen(true)}
                      size="small"
                    >
                      Add Member
                    </Button>
                  }
                >
                  <Table
                    dataSource={mob.members ?? []}
                    columns={memberColumns}
                    rowKey="agent_id"
                    pagination={false}
                    locale={{ emptyText: 'No members yet. Add agents to this team.' }}
                  />
                </Card>

                {/* ── MCP Servers ── */}
                <Card
                  title={`MCP Servers (${(mob.mcp_servers ?? []).length})`}
                  style={{ marginBottom: 24 }}
                  extra={
                    <Button type="primary" icon={<PlusOutlined />} onClick={() => setMcpModalOpen(true)} size="small">
                      Add MCP Server
                    </Button>
                  }
                >
                  {(mob.mcp_servers ?? []).length === 0 ? (
                    <Text type="secondary">No MCP servers assigned. Add servers to give this team tool access.</Text>
                  ) : (
                    <Table
                      dataSource={mob.mcp_servers ?? []}
                      rowKey="catalog_id"
                      pagination={false}
                      columns={[
                        { title: 'Server Name', dataIndex: 'resource_name', key: 'resource_name' },
                        { title: 'Catalog ID', dataIndex: 'catalog_id', key: 'catalog_id', ellipsis: true, render: (v: string) => v.slice(0, 8) + '...' },
                        {
                          title: 'Actions', key: 'actions',
                          render: (_: any, record: { catalog_id: string }) => (
                            <Popconfirm title="Remove this MCP server?" onConfirm={() => removeMcpServer.mutateAsync({ mobId: mob.id, catalogId: record.catalog_id }).then(() => message.success('Removed'))}>
                              <Button type="text" danger icon={<DeleteOutlined />} size="small">Remove</Button>
                            </Popconfirm>
                          ),
                        },
                      ]}
                    />
                  )}
                </Card>
              </>
            ),
          },
          {
            key: 'executions',
            label: 'Executions',
            children: (
              <>
                <div style={{ marginBottom: 16 }}>
                  <Button
                    type="primary"
                    icon={<PlayCircleOutlined />}
                    onClick={() => setExecuteModalOpen(true)}
                    disabled={!mob.members?.length}
                  >
                    Execute Task
                  </Button>
                  {!mob.members?.length && (
                    <Text type="secondary" style={{ marginLeft: 12 }}>
                      Add members before executing
                    </Text>
                  )}
                </div>

                <Table
                  dataSource={executionsData?.items ?? []}
                  columns={executionColumns}
                  rowKey="id"
                  loading={executionsLoading}
                  pagination={
                    (executionsData?.total ?? 0) > 50
                      ? { total: executionsData?.total, pageSize: 50 }
                      : false
                  }
                  locale={{ emptyText: 'No executions yet. Click "Execute Task" to run this team.' }}
                  onRow={(record) => ({
                    style: { cursor: 'pointer' },
                    onClick: () => openExecutionDetail(record.id),
                  })}
                />

                {/* ── Execution Detail Drawer ── */}
                <Drawer
                  title="Execution Detail"
                  placement="right"
                  width={640}
                  open={drawerOpen}
                  onClose={() => { setDrawerOpen(false); setSelectedExecutionId(null); }}
                  extra={
                    selectedExecution?.status === 'running' ? (
                      <Popconfirm
                        title="Cancel this execution?"
                        onConfirm={() => selectedExecutionId && handleCancelExecution(selectedExecutionId)}
                      >
                        <Button danger icon={<StopOutlined />}>Cancel</Button>
                      </Popconfirm>
                    ) : null
                  }
                >
                  {selectedExecution ? (
                    <Space direction="vertical" size="large" style={{ width: '100%' }}>
                      {/* Status & Progress */}
                      <div>
                        <Space style={{ marginBottom: 12 }}>
                          <Tag color={statusColor(selectedExecution.status)}>
                            {selectedExecution.status.toUpperCase()}
                          </Tag>
                          <Text type="secondary">
                            {formatDuration(selectedExecution.started_at, selectedExecution.completed_at)}
                          </Text>
                        </Space>
                        <Progress
                          percent={
                            selectedExecution.total_steps > 0
                              ? Math.round((selectedExecution.steps_completed / selectedExecution.total_steps) * 100)
                              : 0
                          }
                          status={
                            selectedExecution.status === 'failed'
                              ? 'exception'
                              : selectedExecution.status === 'running'
                                ? 'active'
                                : undefined
                          }
                          format={() =>
                            `${selectedExecution.steps_completed} / ${selectedExecution.total_steps} steps`
                          }
                        />
                      </div>

                      {/* Error message */}
                      {selectedExecution.error && (
                        <Card size="small" style={{ borderColor: '#ff4d4f', background: '#fff2f0' }}>
                          <Text type="danger" strong>Error: </Text>
                          <Text type="danger">{selectedExecution.error}</Text>
                        </Card>
                      )}

                      {/* Steps Timeline */}
                      {selectedExecution.steps?.length > 0 && (
                        <div>
                          <Text strong style={{ display: 'block', marginBottom: 12 }}>Steps</Text>
                          <Timeline
                            items={selectedExecution.steps.map((step: any) => ({
                              color:
                                step.status === 'completed' ? 'green' :
                                step.status === 'failed' ? 'red' :
                                step.status === 'running' ? 'blue' : 'gray',
                              children: (
                                <Collapse
                                  size="small"
                                  expandIcon={({ isActive }) => <CaretRightOutlined rotate={isActive ? 90 : 0} />}
                                  items={[
                                    {
                                      key: step.id,
                                      label: (
                                        <Space>
                                          <Text strong>{step.agent_name || step.agent_id}</Text>
                                          {step.role_in_mob && <Tag>{step.role_in_mob}</Tag>}
                                          <Tag color={statusColor(step.status)}>{step.status}</Tag>
                                          {step.latency_ms != null && (
                                            <Text type="secondary" style={{ fontSize: 12 }}>{step.latency_ms}ms</Text>
                                          )}
                                        </Space>
                                      ),
                                      children: (
                                        <Space direction="vertical" size="small" style={{ width: '100%' }}>
                                          {step.input && (
                                            <div>
                                              <Text type="secondary" style={{ fontSize: 12 }}>Input</Text>
                                              <pre style={{
                                                background: '#f5f5f5', padding: 8, borderRadius: 4,
                                                fontSize: 12, maxHeight: 200, overflow: 'auto',
                                                whiteSpace: 'pre-wrap', wordBreak: 'break-word',
                                              }}>
                                                {JSON.stringify(step.input, null, 2)}
                                              </pre>
                                            </div>
                                          )}
                                          {step.output && (
                                            <div>
                                              <Text type="secondary" style={{ fontSize: 12 }}>Output</Text>
                                              <pre style={{
                                                background: '#f5f5f5', padding: 8, borderRadius: 4,
                                                fontSize: 12, maxHeight: 200, overflow: 'auto',
                                                whiteSpace: 'pre-wrap', wordBreak: 'break-word',
                                              }}>
                                                {JSON.stringify(step.output, null, 2)}
                                              </pre>
                                            </div>
                                          )}
                                          {step.error && (
                                            <div>
                                              <Text type="danger" style={{ fontSize: 12 }}>Error: {step.error}</Text>
                                            </div>
                                          )}
                                        </Space>
                                      ),
                                    },
                                  ]}
                                />
                              ),
                            }))}
                          />
                        </div>
                      )}

                      {/* Task Input */}
                      {selectedExecution.task_input && (
                        <Collapse
                          size="small"
                          items={[
                            {
                              key: 'task-input',
                              label: 'Task Input',
                              children: (
                                <pre style={{
                                  background: '#f5f5f5', padding: 8, borderRadius: 4,
                                  fontSize: 12, maxHeight: 300, overflow: 'auto',
                                  whiteSpace: 'pre-wrap', wordBreak: 'break-word',
                                }}>
                                  {JSON.stringify(selectedExecution.task_input, null, 2)}
                                </pre>
                              ),
                            },
                          ]}
                        />
                      )}

                      {/* Result */}
                      {selectedExecution.result && (
                        <Collapse
                          size="small"
                          items={[
                            {
                              key: 'result',
                              label: 'Result',
                              children: (
                                <pre style={{
                                  background: '#f5f5f5', padding: 8, borderRadius: 4,
                                  fontSize: 12, maxHeight: 300, overflow: 'auto',
                                  whiteSpace: 'pre-wrap', wordBreak: 'break-word',
                                }}>
                                  {JSON.stringify(selectedExecution.result, null, 2)}
                                </pre>
                              ),
                            },
                          ]}
                        />
                      )}
                    </Space>
                  ) : (
                    <div style={{ textAlign: 'center', padding: 48 }}>
                      <Spin />
                    </div>
                  )}
                </Drawer>
              </>
            ),
          },
        ]}
      />

      <Modal
        title="Add Member"
        open={addModalOpen}
        onOk={handleAddMember}
        onCancel={() => setAddModalOpen(false)}
        confirmLoading={addMember.isPending}
      >
        <Space direction="vertical" size="middle" style={{ width: '100%' }}>
          <div>
            <Text strong style={{ display: 'block', marginBottom: 8 }}>Agent *</Text>
            <Select
              placeholder="Select an agent"
              value={selectedAgentId || undefined}
              onChange={setSelectedAgentId}
              style={{ width: '100%' }}
              options={availableAgents.map((a) => ({ label: a.name, value: a.id }))}
            />
          </div>
          <div>
            <Text strong style={{ display: 'block', marginBottom: 8 }}>Role in Team</Text>
            <Input
              placeholder="e.g. executor, supervisor, reviewer"
              value={roleInMob}
              onChange={(e) => setRoleInMob(e.target.value)}
            />
          </div>
          <div>
            <Text strong style={{ display: 'block', marginBottom: 8 }}>Execution Order</Text>
            <InputNumber
              min={0}
              value={executionOrder}
              onChange={(v) => setExecutionOrder(v ?? 0)}
              style={{ width: '100%' }}
            />
          </div>
        </Space>
      </Modal>

      {/* ── Add MCP Server Modal ── */}
      <Modal
        title="Add MCP Server"
        open={mcpModalOpen}
        onOk={async () => {
          if (!selectedMcpId) { message.error('Please select an MCP server'); return; }
          const server = allMcpServers.find((m) => m.catalog_id === selectedMcpId);
          if (!server) return;
          await addMcpServer.mutateAsync({ mobId: mob.id, catalog_id: server.catalog_id, resource_name: server.resource_name });
          message.success('MCP server added');
          setMcpModalOpen(false);
          setSelectedMcpId('');
        }}
        onCancel={() => { setMcpModalOpen(false); setSelectedMcpId(''); }}
        confirmLoading={addMcpServer.isPending}
      >
        <div>
          <Text strong style={{ display: 'block', marginBottom: 8 }}>MCP Server *</Text>
          <Select
            placeholder="Select an MCP server"
            value={selectedMcpId || undefined}
            onChange={setSelectedMcpId}
            style={{ width: '100%' }}
            options={availableMcpServers.map((m) => ({
              label: (
                <span>
                  <span style={{ fontWeight: 500 }}>{m.resource_name}</span>
                  <span style={{ color: '#9ca3af', fontSize: 12, marginLeft: 8 }}>{m.description}</span>
                </span>
              ),
              value: m.catalog_id,
            }))}
            notFoundContent={availableMcpServers.length === 0 ? 'No MCP servers available — ask your dept admin to enable some' : undefined}
            showSearch
            filterOption={(input, option) =>
              allMcpServers.find((m) => m.catalog_id === option?.value)?.resource_name?.toLowerCase().includes(input.toLowerCase()) ?? false
            }
          />
        </div>
      </Modal>

      {/* ── Execute Task Modal ── */}
      <Modal
        title="Execute Task"
        open={executeModalOpen}
        onOk={handleExecute}
        onCancel={() => setExecuteModalOpen(false)}
        confirmLoading={executeMob.isPending}
        okText="Execute"
      >
        <Space direction="vertical" size="middle" style={{ width: '100%' }}>
          <div>
            <Text strong style={{ display: 'block', marginBottom: 8 }}>Task Input (JSON)</Text>
            <Input.TextArea
              value={taskInputText}
              onChange={(e) => setTaskInputText(e.target.value)}
              rows={10}
              style={{ fontFamily: 'monospace', fontSize: 13 }}
              placeholder='{ "task": "Describe what this team should do" }'
            />
          </div>
          <Text type="secondary" style={{ fontSize: 12 }}>
            Enter valid JSON. This will be passed as task_input to the team&apos;s execution pipeline ({mob.topology_type} topology).
          </Text>
        </Space>
      </Modal>
    </div>
  );
}

export default TeamDetailPage;
