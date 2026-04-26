/**
 * Dept Admin Workstation — one-page authoring surface for:
 *   1. Bedrock KB build (S3 Vectors / OpenSearch Serverless / Aurora pgvector / Kendra)
 *   2. Tool Studio (NLP coding agent + Monaco + zip upload + CodeBuild deploy)
 *   3. Playground (sync Lambda invoke + log tail + run history)
 *
 * Design intent: the dept admin picks an existing `governance.department_knowledge_bases`
 * or `tools.tools` row from the workstation, then builds/deploys/tests against it.
 * Creation of the owning row happens on the existing Dept KB / Tool admin pages —
 * this page is the *build*, not the *list*.
 */

import React, { useMemo, useState } from 'react';
import {
  Alert,
  Badge,
  Button,
  Card,
  Col,
  Empty,
  Form,
  Input,
  InputNumber,
  message,
  Modal,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
  Upload,
} from 'antd';
import type { TabsProps, UploadProps } from 'antd';
import { UploadOutlined, PlayCircleOutlined, ThunderboltOutlined, CloudUploadOutlined, RocketOutlined } from '@ant-design/icons';
import Editor, { loader } from '@monaco-editor/react';
import {
  useDeptKnowledgeBases,
  type DeptKnowledgeBase,
  useTools,
  useCreateBedrockKb,
  useAddKbDataSource,
  useStartIngestion,
  useIngestionJob,
  useRegisterKendraIndex,
  useCreateCodingSession,
  useCodingSession,
  useCodingMessages,
  useSaveCodingFile,
  useUploadCodingZip,
  useCommitCodingSession,
  useStartToolDeploy,
  useToolDeployment,
  usePlaygroundLimits,
  useInvokeTool,
  useTestRuns,
  useTestRun,
  type ToolDeployment,
  type InvokeResult,
} from '@a2tw/api-client';

const { Text, Paragraph } = Typography;

// Pin Monaco to a CDN URL so we don't ship ~20 MB of worker assets.
loader.config({
  paths: { vs: 'https://cdn.jsdelivr.net/npm/monaco-editor@0.52.0/min/vs' },
});

// ─────────────────────────────────────────────────────────────────────────────
// Shared: pick a dept KB to build against
// ─────────────────────────────────────────────────────────────────────────────

function DeptKbPicker({
  value,
  onChange,
}: {
  value: string | null;
  onChange: (id: string) => void;
}) {
  const { data: kbs, isLoading } = useDeptKnowledgeBases();
  return (
    <Select
      placeholder="Pick a department KB"
      loading={isLoading}
      style={{ width: 360 }}
      value={value || undefined}
      onChange={onChange}
      options={(kbs || []).map((k: DeptKnowledgeBase) => ({
        value: k.id,
        label: `${k.name} — ${k.source_type}`,
      }))}
    />
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Tab 1: Bedrock KB build
// ─────────────────────────────────────────────────────────────────────────────

function KbBuilder() {
  const [deptKbId, setDeptKbId] = useState<string | null>(null);
  const [kbBuildResult, setKbBuildResult] = useState<any>(null);
  const [ingestionJobId, setIngestionJobId] = useState<string | null>(null);

  const create = useCreateBedrockKb();
  const addDs = useAddKbDataSource(kbBuildResult?.id || '');
  const startIng = useStartIngestion();
  const job = useIngestionJob(ingestionJobId);
  const regKendra = useRegisterKendraIndex();

  const [form] = Form.useForm();
  const vectorStoreType = Form.useWatch('vector_store_type', form);

  const onCreateKb = async (values: any) => {
    try {
      let cfg: Record<string, unknown> = {};
      if (values.vector_store_type === 's3_vectors') cfg = { bucket_arn: values.bucket_arn };
      if (values.vector_store_type === 'opensearch_serverless')
        cfg = { collection_arn: values.collection_arn, vector_index_name: values.vector_index_name };
      if (values.vector_store_type === 'aurora_pgvector')
        cfg = {
          resource_arn: values.resource_arn,
          credentials_secret_arn: values.credentials_secret_arn,
          database_name: values.database_name,
          table_name: values.table_name,
        };

      const res = await create.mutateAsync({
        dept_kb_id: deptKbId!,
        name: values.name,
        description: values.description,
        role_arn: values.role_arn,
        embedding_model_arn: values.embedding_model_arn,
        vector_store_type: values.vector_store_type,
        vector_store_config: cfg,
      });
      setKbBuildResult(res);
      form.resetFields();
      message.success('Bedrock KB created — add a data source next');
    } catch (e: any) {
      message.error(String(e?.response?.data?.detail || 'Create KB failed'));
    }
  };

  const onAddDs = async (values: any) => {
    try {
      const res = await addDs.mutateAsync({
        name: values.name,
        s3_bucket: values.s3_bucket,
        s3_prefix: values.s3_prefix,
      });
      message.success(`Data source ${res.name} registered — triggering ingestion`);
      const jobRes = await startIng.mutateAsync({ kbId: kbBuildResult.id, dataSourceId: res.id });
      setIngestionJobId(jobRes.id);
    } catch (e: any) {
      message.error(String(e?.response?.data?.detail || 'Add data source failed'));
    }
  };

  const onRegisterKendra = async (values: any) => {
    if (!deptKbId) return;
    try {
      await regKendra.mutateAsync({
        dept_kb_id: deptKbId,
        name: values.name,
        description: values.description,
        kendra_index_id: values.kendra_index_id,
      });
      message.success('Kendra index registered');
    } catch (e: any) {
      message.error(String(e?.response?.data?.detail || 'Register Kendra failed'));
    }
  };

  return (
    <div>
      <Alert
        type="info"
        showIcon
        message="Pick the dept KB row to build. It must already exist in Dept → Knowledge Bases."
        style={{ marginBottom: 16 }}
      />
      <Space>
        <DeptKbPicker value={deptKbId} onChange={setDeptKbId} />
      </Space>

      <Tabs
        defaultActiveKey="bedrock"
        style={{ marginTop: 16 }}
        items={[
          {
            key: 'bedrock',
            label: 'Bedrock KB (S3 Vectors / OpenSearch / Aurora)',
            children: (
              <Card>
                <Form
                  form={form}
                  layout="vertical"
                  disabled={!deptKbId}
                  onFinish={onCreateKb}
                  initialValues={{
                    vector_store_type: 's3_vectors',
                    embedding_model_arn:
                      'arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0',
                  }}
                >
                  <Row gutter={16}>
                    <Col span={12}>
                      <Form.Item label="KB name" name="name" rules={[{ required: true }]}>
                        <Input placeholder="engineering-docs-kb" />
                      </Form.Item>
                    </Col>
                    <Col span={12}>
                      <Form.Item label="Description" name="description">
                        <Input placeholder="Docs for the engineering dept" />
                      </Form.Item>
                    </Col>
                  </Row>
                  <Form.Item
                    label="Role ARN (Bedrock assumes this to reach S3 / embedding model)"
                    name="role_arn"
                    rules={[{ required: true }]}
                  >
                    <Input placeholder="arn:aws:iam::<account>:role/a2tw-bedrock-kb" />
                  </Form.Item>
                  <Form.Item label="Embedding model ARN" name="embedding_model_arn" rules={[{ required: true }]}>
                    <Input />
                  </Form.Item>
                  <Form.Item label="Vector store" name="vector_store_type" rules={[{ required: true }]}>
                    <Select
                      options={[
                        { value: 's3_vectors', label: 'S3 Vectors (cheapest, new)' },
                        { value: 'opensearch_serverless', label: 'OpenSearch Serverless' },
                        { value: 'aurora_pgvector', label: 'Aurora pgvector' },
                      ]}
                    />
                  </Form.Item>
                  {vectorStoreType === 's3_vectors' && (
                    <Form.Item label="Vector bucket ARN" name="bucket_arn" rules={[{ required: true }]}>
                      <Input placeholder="arn:aws:s3:::my-vector-bucket" />
                    </Form.Item>
                  )}
                  {vectorStoreType === 'opensearch_serverless' && (
                    <>
                      <Form.Item label="Collection ARN" name="collection_arn" rules={[{ required: true }]}>
                        <Input />
                      </Form.Item>
                      <Form.Item label="Vector index name" name="vector_index_name" rules={[{ required: true }]}>
                        <Input />
                      </Form.Item>
                    </>
                  )}
                  {vectorStoreType === 'aurora_pgvector' && (
                    <>
                      <Form.Item label="Cluster resource ARN" name="resource_arn" rules={[{ required: true }]}>
                        <Input />
                      </Form.Item>
                      <Form.Item
                        label="Credentials Secret ARN"
                        name="credentials_secret_arn"
                        rules={[{ required: true }]}
                      >
                        <Input />
                      </Form.Item>
                      <Form.Item label="Database name" name="database_name" rules={[{ required: true }]}>
                        <Input />
                      </Form.Item>
                      <Form.Item label="Table name" name="table_name" rules={[{ required: true }]}>
                        <Input />
                      </Form.Item>
                    </>
                  )}
                  <Button type="primary" htmlType="submit" loading={create.isPending} icon={<RocketOutlined />}>
                    Create Bedrock KB
                  </Button>
                </Form>

                {kbBuildResult && (
                  <>
                    <Alert
                      style={{ marginTop: 16 }}
                      type="success"
                      message={`KB created — Bedrock ID ${kbBuildResult.bedrock_kb_id}`}
                    />
                    <Card title="Add S3 data source" style={{ marginTop: 16 }}>
                      <Form layout="vertical" onFinish={onAddDs}>
                        <Row gutter={16}>
                          <Col span={8}>
                            <Form.Item label="Name" name="name" rules={[{ required: true }]}>
                              <Input placeholder="architecture-docs" />
                            </Form.Item>
                          </Col>
                          <Col span={8}>
                            <Form.Item label="S3 bucket" name="s3_bucket" rules={[{ required: true }]}>
                              <Input placeholder="company-docs" />
                            </Form.Item>
                          </Col>
                          <Col span={8}>
                            <Form.Item label="S3 prefix" name="s3_prefix">
                              <Input placeholder="architecture/" />
                            </Form.Item>
                          </Col>
                        </Row>
                        <Button
                          htmlType="submit"
                          loading={addDs.isPending || startIng.isPending}
                          icon={<ThunderboltOutlined />}
                        >
                          Register + start ingestion
                        </Button>
                      </Form>
                    </Card>
                  </>
                )}

                {ingestionJobId && (
                  <Card title="Ingestion job status" style={{ marginTop: 16 }}>
                    <Space direction="vertical" style={{ width: '100%' }}>
                      <Tag
                        color={
                          job.data?.status === 'complete'
                            ? 'green'
                            : job.data?.status === 'failed'
                            ? 'red'
                            : 'blue'
                        }
                      >
                        {job.data?.status || 'loading…'}
                      </Tag>
                      {job.data?.statistics && (
                        <pre style={{ fontSize: 12, background: '#fafafa', padding: 8 }}>
                          {JSON.stringify(job.data.statistics, null, 2)}
                        </pre>
                      )}
                      {!!(job.data?.failure_reasons || []).length && (
                        <Alert type="error" message={(job.data.failure_reasons || []).join('\n')} />
                      )}
                    </Space>
                  </Card>
                )}
              </Card>
            ),
          },
          {
            key: 'kendra',
            label: 'Kendra (register existing index)',
            children: (
              <Card>
                <Alert
                  type="warning"
                  showIcon
                  style={{ marginBottom: 16 }}
                  message="Kendra indexes cost $810+/mo. We do not create them — supply an existing index ID."
                />
                <Form layout="vertical" disabled={!deptKbId} onFinish={onRegisterKendra}>
                  <Form.Item label="KB name" name="name" rules={[{ required: true }]}>
                    <Input />
                  </Form.Item>
                  <Form.Item label="Description" name="description">
                    <Input />
                  </Form.Item>
                  <Form.Item
                    label="Kendra index ID"
                    name="kendra_index_id"
                    rules={[
                      { required: true },
                      {
                        // Kendra IDs are opaque UUID-style strings; reject
                        // obvious garbage early. Backend still does the
                        // authoritative account-scope check via DescribeIndex.
                        pattern: /^[A-Za-z0-9-]{8,128}$/,
                        message: 'Looks like an invalid Kendra index ID',
                      },
                    ]}
                    extra="Opaque ID — we verify org-account ownership via DescribeIndex"
                  >
                    <Input />
                  </Form.Item>
                  <Button type="primary" htmlType="submit" loading={regKendra.isPending}>
                    Register Kendra index
                  </Button>
                </Form>
              </Card>
            ),
          },
        ]}
      />
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Tab 2: Tool Studio (coding agent + Monaco + deploy)
// ─────────────────────────────────────────────────────────────────────────────

const DEFAULT_STUB_PY = `def handler(event, context):
    # Entry point for this Lambda tool.
    # Return a JSON-serializable dict.
    return {"ok": True, "echo": event}
`;

function ToolStudio() {
  const [toolId, setToolId] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [deploymentId, setDeploymentId] = useState<string | null>(null);
  const [activeFile, setActiveFile] = useState<string>('handler.py');
  const [editorContent, setEditorContent] = useState<string>(DEFAULT_STUB_PY);

  const { data: tools, isLoading: toolsLoading } = useTools({ limit: 100 });
  const createSession = useCreateCodingSession();
  const session = useCodingSession(sessionId);
  const saveFile = useSaveCodingFile(sessionId || '');
  const uploadZip = useUploadCodingZip(sessionId || '');
  const commit = useCommitCodingSession(sessionId || '');
  const startDeploy = useStartToolDeploy();
  const deployment = useToolDeployment(deploymentId);

  const lambdaToolOptions = useMemo(
    () => (tools?.items || []).map((t) => ({ value: t.id, label: `${t.name} (${t.tool_type})` })),
    [tools],
  );

  const onOpenSession = async () => {
    if (!toolId) {
      message.warning('Pick a tool first');
      return;
    }
    try {
      const sess = await createSession.mutateAsync(toolId);
      setSessionId(sess.id);
      message.success('Session opened');
    } catch (e: any) {
      message.error(String(e?.response?.data?.detail || 'Could not open session'));
    }
  };

  const onSaveFile = async () => {
    if (!sessionId) return;
    try {
      await saveFile.mutateAsync({ path: activeFile, content: editorContent });
      message.success(`Saved ${activeFile}`);
    } catch (e: any) {
      message.error(String(e?.response?.data?.detail || 'Save failed'));
    }
  };

  const uploadProps: UploadProps = {
    accept: '.zip',
    maxCount: 1,
    showUploadList: false,
    beforeUpload: async (file) => {
      if (!sessionId) {
        message.warning('Open a session first');
        return Upload.LIST_IGNORE;
      }
      // Backend caps zip upload at 50 MiB. Reject client-side so we don't
      // waste bandwidth on a doomed request.
      const MAX_ZIP_BYTES = 50 * 1024 * 1024;
      if (file.size > MAX_ZIP_BYTES) {
        message.error(
          `Zip is ${(file.size / 1024 / 1024).toFixed(1)} MiB; max is 50 MiB`,
        );
        return Upload.LIST_IGNORE;
      }
      try {
        const res = await uploadZip.mutateAsync(file);
        message.success(`Uploaded ${res.files_uploaded} files (${res.bytes} bytes)`);
      } catch (e: any) {
        message.error(String(e?.response?.data?.detail || 'Upload failed'));
      }
      return Upload.LIST_IGNORE;
    },
  };

  const onCommitAndDeploy = async (values: any) => {
    if (!sessionId || !toolId) return;
    try {
      const artifact = await commit.mutateAsync({
        runtime: values.runtime,
        handler: values.handler,
        source: 'manual_edit',
      });
      message.success('Workspace committed — triggering CodeBuild');
      if (!artifact.version_id) {
        throw new Error('Commit response missing version_id; backend out of sync');
      }
      const deploy = await startDeploy.mutateAsync({
        tool_id: toolId,
        version_id: artifact.version_id,
        artifact_id: artifact.artifact_id,
        lambda_timeout_seconds: values.lambda_timeout_seconds || 30,
        lambda_memory_mb: values.lambda_memory_mb || 512,
      });
      setDeploymentId(deploy.id);
    } catch (e: any) {
      message.error(String(e?.response?.data?.detail || e?.message || 'Commit / deploy failed'));
    }
  };

  return (
    <div>
      <Space style={{ marginBottom: 16 }}>
        <Select
          placeholder="Pick a tool to author"
          loading={toolsLoading}
          style={{ width: 360 }}
          value={toolId || undefined}
          onChange={setToolId}
          options={lambdaToolOptions}
        />
        <Button onClick={onOpenSession} type="primary" icon={<ThunderboltOutlined />} disabled={!toolId}>
          Open coding session
        </Button>
        <Badge status={sessionId ? 'success' : 'default'} text={sessionId ? 'Session active' : 'No session'} />
      </Space>

      <Row gutter={16}>
        <Col span={16}>
          <Card
            title={
              <Space>
                <Input
                  size="small"
                  style={{ width: 220 }}
                  value={activeFile}
                  onChange={(e) => setActiveFile(e.target.value)}
                />
                <Button size="small" onClick={onSaveFile} loading={saveFile.isPending} disabled={!sessionId}>
                  Save
                </Button>
                <Upload {...uploadProps}>
                  <Button size="small" icon={<UploadOutlined />} disabled={!sessionId}>
                    Upload zip
                  </Button>
                </Upload>
              </Space>
            }
          >
            <Editor
              height="520px"
              defaultLanguage="python"
              value={editorContent}
              onChange={(v) => setEditorContent(v || '')}
              options={{ minimap: { enabled: false }, fontSize: 13, automaticLayout: true }}
            />
          </Card>
        </Col>
        <Col span={8}>
          <Card title="Commit & deploy" size="small">
            <Form
              layout="vertical"
              onFinish={onCommitAndDeploy}
              initialValues={{
                runtime: 'python3.12',
                handler: 'handler.handler',
                lambda_timeout_seconds: 30,
                lambda_memory_mb: 512,
              }}
              disabled={!sessionId}
            >
              <Form.Item label="Runtime" name="runtime" rules={[{ required: true }]}>
                <Select
                  options={[
                    { value: 'python3.11', label: 'Python 3.11' },
                    { value: 'python3.12', label: 'Python 3.12' },
                    { value: 'python3.13', label: 'Python 3.13' },
                    { value: 'nodejs20.x', label: 'Node 20' },
                    { value: 'nodejs22.x', label: 'Node 22' },
                  ]}
                />
              </Form.Item>
              <Form.Item
                label="Handler"
                name="handler"
                rules={[
                  { required: true },
                  {
                    // Mirrors the backend regex in coding_agent_engine.py /
                    // tool_lambda_builder.py: must start with alphanum/_,
                    // then any of [A-Za-z0-9_./-], then .function.
                    pattern: /^[A-Za-z0-9_][A-Za-z0-9_.\-/]{0,254}\.[A-Za-z0-9_]+$/,
                    message: 'Must match module.function (e.g. handler.handler)',
                  },
                ]}
              >
                <Input />
              </Form.Item>
              <Form.Item label="Timeout (s)" name="lambda_timeout_seconds">
                <InputNumber min={1} max={900} style={{ width: '100%' }} />
              </Form.Item>
              <Form.Item label="Memory (MB)" name="lambda_memory_mb">
                <InputNumber min={128} max={10240} step={64} style={{ width: '100%' }} />
              </Form.Item>
              <Button
                type="primary"
                htmlType="submit"
                loading={commit.isPending || startDeploy.isPending}
                icon={<CloudUploadOutlined />}
                block
              >
                Commit & deploy
              </Button>
            </Form>
          </Card>

          {deployment.data && <DeployStatusCard d={deployment.data} />}
        </Col>
      </Row>
    </div>
  );
}

function DeployStatusCard({ d }: { d: ToolDeployment }) {
  const colorFor = {
    pending: 'default',
    building: 'blue',
    deploying: 'blue',
    succeeded: 'green',
    failed: 'red',
    cancelled: 'default',
  } as const;
  return (
    <Card size="small" title="Deploy status" style={{ marginTop: 16 }}>
      <Space direction="vertical" style={{ width: '100%' }}>
        <Tag color={colorFor[d.status] || 'default'}>{d.status}</Tag>
        <Text type="secondary">{d.lambda_function_name}</Text>
        {d.lambda_function_arn && <Text code style={{ fontSize: 11 }}>{d.lambda_function_arn}</Text>}
        {d.error_message && <Alert type="error" message={d.error_message} />}
        {d.logs_tail && (
          <pre style={{ fontSize: 11, background: '#fafafa', padding: 8, maxHeight: 200, overflow: 'auto' }}>
            {d.logs_tail}
          </pre>
        )}
      </Space>
    </Card>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Tab 3: Playground
// ─────────────────────────────────────────────────────────────────────────────

function Playground() {
  const [deploymentId, setDeploymentId] = useState<string>('');
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [payloadText, setPayloadText] = useState('{\n  "hello": "world"\n}');
  const [lastResult, setLastResult] = useState<InvokeResult | null>(null);

  const { data: limits } = usePlaygroundLimits();
  const invoke = useInvokeTool(deploymentId);
  const runs = useTestRuns(deploymentId || null);
  const run = useTestRun(selectedRunId);

  const onInvoke = async () => {
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(payloadText);
    } catch {
      message.error('Payload is not valid JSON');
      return;
    }
    if (!deploymentId) {
      message.warning('Paste a deployment ID first');
      return;
    }
    try {
      const res = await invoke.mutateAsync(parsed);
      setLastResult(res);
      setSelectedRunId(res.id);
      message.success(`Invoke ${res.status} in ${res.duration_ms ?? '?'}ms`);
    } catch (e: any) {
      message.error(String(e?.response?.data?.detail || 'Invoke failed'));
    }
  };

  return (
    <div>
      <Alert
        type="warning"
        showIcon
        style={{ marginBottom: 16 }}
        message="Playground logs may contain sensitive data printed by your Lambda. Don't test with production customer data."
      />
      <Row gutter={16}>
        <Col span={12}>
          <Card
            title="Request"
            size="small"
            extra={
              limits && (
                <Text type="secondary">
                  max {(limits.max_payload_bytes / 1024).toFixed(0)} KiB · timeout {limits.invoke_timeout_seconds}s
                </Text>
              )
            }
          >
            <Input
              placeholder="deployment_id (uuid from Tool Studio deploy)"
              value={deploymentId}
              onChange={(e) => setDeploymentId(e.target.value)}
              style={{ marginBottom: 8 }}
            />
            <Input.TextArea
              rows={10}
              value={payloadText}
              onChange={(e) => setPayloadText(e.target.value)}
              style={{ fontFamily: 'monospace', fontSize: 12 }}
            />
            <Button
              type="primary"
              icon={<PlayCircleOutlined />}
              onClick={onInvoke}
              loading={invoke.isPending}
              style={{ marginTop: 8 }}
            >
              Invoke
            </Button>
          </Card>
        </Col>
        <Col span={12}>
          <Card title="Latest result" size="small">
            {!lastResult && <Empty description="No invoke yet" />}
            {lastResult && (
              <Space direction="vertical" style={{ width: '100%' }}>
                <Row gutter={16}>
                  <Col span={8}>
                    <Statistic title="Status" value={lastResult.status} />
                  </Col>
                  <Col span={8}>
                    <Statistic title="Duration" value={lastResult.duration_ms ?? '?'} suffix="ms" />
                  </Col>
                  <Col span={8}>
                    <Statistic title="Memory" value={lastResult.memory_used_mb ?? '?'} suffix="MB" />
                  </Col>
                </Row>
                {lastResult.function_error && (
                  <Alert type="error" message={`${lastResult.function_error} — see logs`} />
                )}
                <Paragraph strong style={{ marginTop: 12, marginBottom: 4 }}>
                  Response
                </Paragraph>
                <pre style={{ fontSize: 11, background: '#fafafa', padding: 8, maxHeight: 160, overflow: 'auto' }}>
                  {JSON.stringify(lastResult.response, null, 2)}
                </pre>
                <Paragraph strong style={{ marginBottom: 4 }}>
                  Log tail
                </Paragraph>
                <pre style={{ fontSize: 11, background: '#fafafa', padding: 8, maxHeight: 160, overflow: 'auto' }}>
                  {lastResult.log_tail || '(no logs)'}
                </pre>
              </Space>
            )}
          </Card>
        </Col>
      </Row>

      <Card title="Run history" size="small" style={{ marginTop: 16 }}>
        <Table
          size="small"
          rowKey="id"
          dataSource={runs.data || []}
          loading={runs.isLoading}
          pagination={false}
          onRow={(r) => ({ onClick: () => setSelectedRunId(r.id) })}
          columns={[
            { title: 'Started', dataIndex: 'started_at', render: (v: string) => new Date(v).toLocaleString() },
            {
              title: 'Status',
              dataIndex: 'status',
              render: (s: string) => (
                <Tag color={s === 'succeeded' ? 'green' : s === 'running' ? 'blue' : 'red'}>{s}</Tag>
              ),
            },
            { title: 'Duration', dataIndex: 'duration_ms', render: (v: number | null) => (v ? `${v}ms` : '—') },
            { title: 'Memory', dataIndex: 'memory_used_mb', render: (v: number | null) => (v ? `${v}MB` : '—') },
            { title: 'Error', dataIndex: 'error_type' },
          ]}
        />
        <Modal
          title="Run detail"
          open={Boolean(selectedRunId) && Boolean(run.data)}
          onCancel={() => setSelectedRunId(null)}
          onOk={() => setSelectedRunId(null)}
          width={800}
        >
          {run.data && (
            <Space direction="vertical" style={{ width: '100%' }}>
              <Text strong>Request payload</Text>
              <pre style={{ fontSize: 11, background: '#fafafa', padding: 8, maxHeight: 160, overflow: 'auto' }}>
                {JSON.stringify(run.data.request_payload, null, 2)}
              </pre>
              <Text strong>Response</Text>
              <pre style={{ fontSize: 11, background: '#fafafa', padding: 8, maxHeight: 160, overflow: 'auto' }}>
                {JSON.stringify(run.data.response_payload, null, 2)}
              </pre>
              <Text strong>Log tail</Text>
              <pre style={{ fontSize: 11, background: '#fafafa', padding: 8, maxHeight: 240, overflow: 'auto' }}>
                {run.data.log_tail || '(no logs)'}
              </pre>
            </Space>
          )}
        </Modal>
      </Card>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Page
// ─────────────────────────────────────────────────────────────────────────────

export default function DeptWorkstationPage() {
  const items: TabsProps['items'] = [
    { key: 'kb', label: 'Knowledge Bases', children: <KbBuilder /> },
    { key: 'tools', label: 'Tool Studio', children: <ToolStudio /> },
    { key: 'playground', label: 'Playground', children: <Playground /> },
  ];
  return (
    <div style={{ padding: 24 }}>
      <Typography.Title level={3} style={{ marginBottom: 8 }}>
        Dept Admin Workstation
      </Typography.Title>
      <Paragraph type="secondary" style={{ marginBottom: 16 }}>
        Build Bedrock KBs, author Lambda-backed tools, and test them end-to-end.
      </Paragraph>
      <Tabs defaultActiveKey="kb" items={items} />
    </div>
  );
}
