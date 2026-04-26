import React, { useState } from 'react';
import {
  Button, Card, Col, Descriptions, Drawer, Empty, Form, Input, Modal, Popconfirm,
  Row, Select, Space, Steps, Tag, Typography, message,
} from 'antd';
import {
  PlusOutlined, DeleteOutlined, DatabaseOutlined, FolderOpenOutlined,
  CloudServerOutlined, HddOutlined, SearchOutlined, EditOutlined,
} from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import {
  useDataSources, useCreateDataSource, useDeleteDataSource, useUpdateDataSource,
  useResources, type DataSource,
} from '@a2tw/api-client';

const { Text, Paragraph } = Typography;
const { TextArea } = Input;

// Source type display config
const SOURCE_TYPE_META: Record<string, { label: string; icon: React.ReactNode; color: string; description: string }> = {
  s3_prefix:        { label: 'S3 Prefix',         icon: <FolderOpenOutlined />,  color: '#52c41a', description: 'A directory path within an S3 bucket' },
  dynamodb_table:   { label: 'DynamoDB Table',     icon: <HddOutlined />,         color: '#722ed1', description: 'A DynamoDB table for key-value data' },
  bedrock_kb:       { label: 'Knowledge Base',     icon: <CloudServerOutlined />, color: '#13c2c2', description: 'A Bedrock Knowledge Base for RAG' },
  rds_database:     { label: 'RDS Database',       icon: <DatabaseOutlined />,    color: '#1677ff', description: 'A database within an RDS instance' },
  opensearch_index: { label: 'OpenSearch Index',   icon: <SearchOutlined />,      color: '#9254de', description: 'An index in an OpenSearch domain' },
};

// Helper to format source_config for display
function formatConfig(ds: DataSource): string {
  const c = ds.source_config;
  switch (ds.source_type) {
    case 's3_prefix': return `s3://${c.bucket || ''}/${c.prefix || ''}`;
    case 'dynamodb_table': return c.table_name || '';
    case 'bedrock_kb': return c.kb_id || '';
    case 'rds_database': return `${c.instance_id || ''}/${c.database_name || ''}`;
    case 'opensearch_index': return `${c.domain_name || ''}/${c.index_name || ''}`;
    default: return JSON.stringify(c);
  }
}

function DataSourcesPage() {
  const [createOpen, setCreateOpen] = useState(false);
  const [detailDrawer, setDetailDrawer] = useState<DataSource | null>(null);
  const [createStep, setCreateStep] = useState(0);
  const [form] = Form.useForm();
  // Source type is driven by plain React state — antd's Form.useWatch was
  // not re-rendering step 1 reliably when the card click updated the form
  // store, leaving the picker showing S3 buckets for every selected type.
  const [selectedSourceType, setSelectedSourceType] = useState<string>('s3_prefix');

  const [editingDsDescription, setEditingDsDescription] = useState(false);
  const [dsDescriptionValue, setDsDescriptionValue] = useState('');
  const [editingDsInstructions, setEditingDsInstructions] = useState(false);
  const [dsInstructionsValue, setDsInstructionsValue] = useState('');

  const { data, isLoading } = useDataSources();
  const createDS = useCreateDataSource();
  const deleteDS = useDeleteDataSource();
  const updateDS = useUpdateDataSource();
  const { data: resourcesData } = useResources();

  const dataSources = data?.items ?? [];
  const allResources: any[] = (resourcesData as any)?.resources ?? [];

  // Filter discovered resources by source type for the picker
  const getResourceOptions = (sourceType: string) => {
    const typeMap: Record<string, string[]> = {
      s3_prefix: ['s3_bucket'],
      dynamodb_table: ['dynamodb_table'],
      bedrock_kb: ['knowledge_base'],
      rds_database: ['rds_instance', 'rds_cluster'],
      opensearch_index: ['opensearch_domain'],
    };
    const allowedTypes = typeMap[sourceType] || [];
    return allResources
      .filter((r) => allowedTypes.includes(r.resource_type))
      .map((r) => ({ label: r.name, value: r.arn, resource: r }));
  };

  const handleCreate = async () => {
    try {
      const values = form.getFieldsValue(true);
      if (!values.name || !values.name.trim()) {
        message.warning('Please enter a name');
        return;
      }

      const sourceConfig: Record<string, any> = {};
      const resource = allResources.find((r) => r.arn === values.discovered_resource_arn);

      switch (selectedSourceType) {
        case 's3_prefix':
          sourceConfig.bucket = resource?.name || values.bucket || '';
          sourceConfig.prefix = values.prefix || '';
          break;
        case 'dynamodb_table':
          sourceConfig.table_name = resource?.name || '';
          break;
        case 'bedrock_kb':
          sourceConfig.kb_id = resource?.details?.kb_id || resource?.name || '';
          break;
        case 'rds_database':
          sourceConfig.instance_id = resource?.name || '';
          sourceConfig.database_name = values.database_name || '';
          break;
        case 'opensearch_index':
          sourceConfig.domain_name = resource?.name || '';
          sourceConfig.index_name = values.index_name || '';
          break;
      }

      await createDS.mutateAsync({
        name: values.name.trim(),
        description: values.description || '',
        instructions: values.instructions || undefined,
        source_type: selectedSourceType,
        source_config: sourceConfig,
        discovered_resource_arn: values.discovered_resource_arn || undefined,
        region: resource?.region || 'us-east-1',
      });
      message.success('Data source created');
      form.resetFields();
      setCreateStep(0);
      setSelectedSourceType('s3_prefix');
      setCreateOpen(false);
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.response?.data?.detail || err?.message || 'Failed to create data source');
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await deleteDS.mutateAsync(id);
      message.success('Data source deleted');
      setDetailDrawer(null);
    } catch {
      message.error('Failed to delete data source');
    }
  };

  const getMeta = (type: string) => SOURCE_TYPE_META[type] || { label: type, icon: <DatabaseOutlined />, color: '#8c8c8c', description: '' };

  return (
    <div>
      <PageHeader
        title="Data Sources"
        subtitle="Define reusable data source bindings to AWS resources for your AI systems"
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
            Create Data Source
          </Button>
        }
      />

      {/* ── Data Source Cards ── */}
      {dataSources.length === 0 && !isLoading ? (
        <Card>
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="No data sources yet. Create one to bind AWS resources to your AI systems."
          >
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
              Create Data Source
            </Button>
          </Empty>
        </Card>
      ) : (
        <Row gutter={[16, 16]}>
          {dataSources.map((ds) => {
            const meta = getMeta(ds.source_type);
            return (
              <Col xs={24} sm={12} lg={8} key={ds.id}>
                <Card
                  size="small"
                  hoverable
                  onClick={() => setDetailDrawer(ds)}
                  style={{ cursor: 'pointer' }}
                >
                  <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
                    <div style={{
                      width: 40, height: 40, borderRadius: 8, flexShrink: 0,
                      background: `${meta.color}15`,
                      display: 'flex', alignItems: 'center', justifyContent: 'center',
                      fontSize: 18, color: meta.color,
                    }}>
                      {meta.icon}
                    </div>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
                        <Text strong ellipsis>{ds.name}</Text>
                        <Tag color={meta.color} style={{ fontSize: 11, flexShrink: 0 }}>{meta.label}</Tag>
                      </div>
                      <Text type="secondary" style={{ fontSize: 12 }} ellipsis>
                        {formatConfig(ds)}
                      </Text>
                      {ds.description && (
                        <Paragraph type="secondary" style={{ fontSize: 12, marginBottom: 0, marginTop: 4 }} ellipsis={{ rows: 2 }}>
                          {ds.description}
                        </Paragraph>
                      )}
                      <div style={{ marginTop: 6 }}>
                        {ds.region && <Tag style={{ fontSize: 10 }}>{ds.region}</Tag>}
                        {ds.mob_ids.length > 0 && <Tag color="blue" style={{ fontSize: 10 }}>{ds.mob_ids.length} MOB{ds.mob_ids.length > 1 ? 's' : ''}</Tag>}
                        {ds.workspace_ids.length > 0 && <Tag color="purple" style={{ fontSize: 10 }}>{ds.workspace_ids.length} Workspace{ds.workspace_ids.length > 1 ? 's' : ''}</Tag>}
                      </div>
                    </div>
                  </div>
                </Card>
              </Col>
            );
          })}
        </Row>
      )}

      {/* ── Detail Drawer ── */}
      <Drawer
        title={detailDrawer ? (
          <Space>
            <span style={{ color: getMeta(detailDrawer.source_type).color, fontSize: 20 }}>
              {getMeta(detailDrawer.source_type).icon}
            </span>
            {detailDrawer.name}
          </Space>
        ) : ''}
        open={!!detailDrawer}
        onClose={() => { setDetailDrawer(null); setEditingDsDescription(false); setEditingDsInstructions(false); }}
        width={480}
        extra={detailDrawer && (
          <Popconfirm title="Delete this data source?" onConfirm={() => handleDelete(detailDrawer.id)}>
            <Button danger icon={<DeleteOutlined />} size="small">Delete</Button>
          </Popconfirm>
        )}
      >
        {detailDrawer && (() => {
          const ds = detailDrawer;
          const meta = getMeta(ds.source_type);
          return (
            <>
              <Descriptions column={1} size="small" bordered>
                <Descriptions.Item label="Type">
                  <Tag color={meta.color}>{meta.label}</Tag>
                </Descriptions.Item>
                <Descriptions.Item label="Resource Path">
                  <Text code>{formatConfig(ds)}</Text>
                </Descriptions.Item>
                <Descriptions.Item label="Description">
                  {editingDsDescription ? (
                    <Space direction="vertical" style={{ width: '100%' }}>
                      <TextArea value={dsDescriptionValue} onChange={(e) => setDsDescriptionValue(e.target.value)} rows={3} />
                      <Space>
                        <Button size="small" type="primary" onClick={async () => {
                          try {
                            await updateDS.mutateAsync({ id: ds.id, description: dsDescriptionValue.trim() });
                            setDetailDrawer({ ...ds, description: dsDescriptionValue.trim() });
                            message.success('Description updated');
                            setEditingDsDescription(false);
                          } catch { message.error('Failed to update description'); }
                        }} loading={updateDS.isPending}>Save</Button>
                        <Button size="small" onClick={() => setEditingDsDescription(false)}>Cancel</Button>
                      </Space>
                    </Space>
                  ) : (
                    <span>
                      {ds.description || <Text type="secondary">Not set</Text>}
                      <Button type="link" size="small" icon={<EditOutlined />}
                        onClick={() => { setDsDescriptionValue(ds.description || ''); setEditingDsDescription(true); }}
                      />
                    </span>
                  )}
                </Descriptions.Item>
                <Descriptions.Item label="Usage Instructions">
                  {editingDsInstructions ? (
                    <Space direction="vertical" style={{ width: '100%' }}>
                      <TextArea value={dsInstructionsValue} onChange={(e) => setDsInstructionsValue(e.target.value)} rows={3} />
                      <Space>
                        <Button size="small" type="primary" onClick={async () => {
                          try {
                            await updateDS.mutateAsync({ id: ds.id, instructions: dsInstructionsValue.trim() });
                            setDetailDrawer({ ...ds, instructions: dsInstructionsValue.trim() });
                            message.success('Instructions updated');
                            setEditingDsInstructions(false);
                          } catch { message.error('Failed to update instructions'); }
                        }} loading={updateDS.isPending}>Save</Button>
                        <Button size="small" onClick={() => setEditingDsInstructions(false)}>Cancel</Button>
                      </Space>
                    </Space>
                  ) : (
                    <span>
                      {ds.instructions || <Text type="secondary">Not set</Text>}
                      <Button type="link" size="small" icon={<EditOutlined />}
                        onClick={() => { setDsInstructionsValue(ds.instructions || ''); setEditingDsInstructions(true); }}
                      />
                    </span>
                  )}
                </Descriptions.Item>
                <Descriptions.Item label="Region"><Tag color="blue">{ds.region}</Tag></Descriptions.Item>
                <Descriptions.Item label="Status">
                  <Tag color={ds.status === 'active' ? 'success' : 'default'}>{ds.status}</Tag>
                </Descriptions.Item>
                {ds.discovered_resource_arn && (
                  <Descriptions.Item label="Source ARN">
                    <Text copyable style={{ fontSize: 11, wordBreak: 'break-all' }}>{ds.discovered_resource_arn}</Text>
                  </Descriptions.Item>
                )}
              </Descriptions>

              {Object.keys(ds.source_config).length > 0 && (
                <>
                  <Text strong style={{ display: 'block', marginTop: 16, marginBottom: 8 }}>Configuration</Text>
                  <Descriptions column={1} size="small" bordered>
                    {Object.entries(ds.source_config).map(([k, v]) => (
                      <Descriptions.Item key={k} label={k.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())}>
                        <Text>{String(v)}</Text>
                      </Descriptions.Item>
                    ))}
                  </Descriptions>
                </>
              )}

              <Text strong style={{ display: 'block', marginTop: 16, marginBottom: 8 }}>Bindings</Text>
              <div>
                {ds.mob_ids.length > 0 ? (
                  ds.mob_ids.map((id) => <Tag key={id} color="blue">MOB: {id.slice(0, 8)}...</Tag>)
                ) : (
                  <Text type="secondary" style={{ fontSize: 12 }}>Not assigned to any MOBs</Text>
                )}
              </div>
              <div style={{ marginTop: 8 }}>
                {ds.workspace_ids.length > 0 ? (
                  ds.workspace_ids.map((id) => <Tag key={id} color="purple">Workspace: {id.slice(0, 8)}...</Tag>)
                ) : (
                  <Text type="secondary" style={{ fontSize: 12 }}>Not assigned to any Workspaces</Text>
                )}
              </div>
            </>
          );
        })()}
      </Drawer>

      {/* ── Create Modal with Steps ── */}
      <Modal
        title="Create Data Source"
        open={createOpen}
        onCancel={() => {
          form.resetFields();
          setCreateStep(0);
          setSelectedSourceType('s3_prefix');
          setCreateOpen(false);
        }}
        width={560}
        footer={
          <Space>
            {createStep > 0 && <Button onClick={() => setCreateStep(createStep - 1)}>Back</Button>}
            {createStep < 2 ? (
              <Button type="primary" onClick={() => setCreateStep(createStep + 1)}>Next</Button>
            ) : (
              <Button type="primary" onClick={handleCreate} loading={createDS.isPending}>Create</Button>
            )}
          </Space>
        }
        destroyOnClose
      >
        <Steps current={createStep} size="small" style={{ marginBottom: 24 }} items={[
          { title: 'Source Type' },
          { title: 'Select Resource' },
          { title: 'Details' },
        ]} />

        <Form form={form} layout="vertical" initialValues={{ source_type: 's3_prefix', region: 'us-east-1' }}>
          {/* Step 0: Choose source type. Cards drive a plain React useState
              (selectedSourceType); we also mirror the value into the antd
              form store for consistency with other fields, but step 1
              reads from state so the picker is always in sync with the
              user's last click. */}
          {createStep === 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {Object.entries(SOURCE_TYPE_META).map(([type, meta]) => (
                <Card
                  key={type}
                  size="small"
                  hoverable
                  style={{
                    cursor: 'pointer',
                    borderColor: selectedSourceType === type ? meta.color : undefined,
                    borderWidth: selectedSourceType === type ? 2 : 1,
                  }}
                  onClick={() => {
                    setSelectedSourceType(type);
                    form.setFieldValue('source_type', type);
                    form.setFieldValue('discovered_resource_arn', undefined);
                  }}
                >
                  <Space>
                    <span style={{ color: meta.color, fontSize: 20 }}>{meta.icon}</span>
                    <div>
                      <Text strong>{meta.label}</Text>
                      <br />
                      <Text type="secondary" style={{ fontSize: 12 }}>{meta.description}</Text>
                    </div>
                  </Space>
                </Card>
              ))}
            </div>
          )}

          {/* Step 1: Select discovered resource + leaf config.
              Pick the label for the resource picker per type, plus the
              extra inputs required to fully identify the data source.
              Picker is keyed on selectedSourceType so options refresh
              when the user goes back and switches type. */}
          {createStep === 1 && (
            <>
              {(() => {
                const pickerLabel: Record<string, string> = {
                  s3_prefix: 'S3 Bucket',
                  dynamodb_table: 'DynamoDB Table',
                  bedrock_kb: 'Bedrock Knowledge Base',
                  rds_database: 'RDS Instance / Cluster',
                  opensearch_index: 'OpenSearch Domain',
                };
                const label = pickerLabel[selectedSourceType] || 'Discovered Resource';
                const count = getResourceOptions(selectedSourceType).length;
                return (
                  <Form.Item
                    key={`picker-${selectedSourceType}`}
                    name="discovered_resource_arn"
                    label={`${label} (${count} available)`}
                    rules={[{ required: true, message: `Select a ${label.toLowerCase()} first` }]}
                  >
                    <Select
                      showSearch
                      placeholder={
                        allResources.length === 0
                          ? 'No resources — click "Scan Resources" on Credentials page first'
                          : count === 0
                          ? `No ${label.toLowerCase()}s found in your scan`
                          : `Choose a ${label.toLowerCase()}...`
                      }
                      optionFilterProp="label"
                      options={getResourceOptions(selectedSourceType)}
                      allowClear
                      notFoundContent={
                        allResources.length === 0
                          ? 'Scan resources first on the Credentials page'
                          : 'No matching resources for this type'
                      }
                    />
                  </Form.Item>
                );
              })()}

              {selectedSourceType === 's3_prefix' && (
                <Form.Item
                  name="prefix"
                  label="Prefix / Directory Path"
                  tooltip="Optional — leave blank to use the whole bucket"
                >
                  <Input placeholder="e.g. data/csv/2026/" addonBefore="s3://bucket/" />
                </Form.Item>
              )}
              {selectedSourceType === 'rds_database' && (
                <Form.Item
                  name="database_name"
                  label="Database Name"
                  rules={[{ required: true, message: 'Database name is required for RDS data sources' }]}
                >
                  <Input placeholder="e.g. analytics, production" />
                </Form.Item>
              )}
              {selectedSourceType === 'opensearch_index' && (
                <Form.Item
                  name="index_name"
                  label="Index Name"
                  rules={[{ required: true, message: 'Index name is required for OpenSearch data sources' }]}
                >
                  <Input placeholder="e.g. embeddings, documents" />
                </Form.Item>
              )}
              {selectedSourceType === 'dynamodb_table' && (
                <Paragraph type="secondary" style={{ fontSize: 12 }}>
                  The DynamoDB table you pick above fully identifies the data source — no extra configuration needed here.
                </Paragraph>
              )}
              {selectedSourceType === 'bedrock_kb' && (
                <Paragraph type="secondary" style={{ fontSize: 12 }}>
                  The Bedrock Knowledge Base you pick above fully identifies the data source — no extra configuration needed here.
                </Paragraph>
              )}
            </>
          )}

          {/* Step 2: Name + Description */}
          {createStep === 2 && (
            <>
              <Form.Item name="name" label="Data Source Name" rules={[{ required: true, min: 1, max: 200 }]}>
                <Input placeholder="e.g. Sales CSV Data, User Events Table" />
              </Form.Item>
              <Form.Item name="description" label="Description">
                <TextArea
                  rows={4}
                  placeholder="Describe this data source — what data it contains, its schema, how it should be used by AI agents..."
                />
              </Form.Item>
              <Form.Item
                name="instructions"
                label="Usage Instructions"
                tooltip="How should AI agents use this data source? Include constraints, access patterns, PII handling rules."
              >
                <TextArea
                  rows={3}
                  placeholder="e.g., Contains PII — always filter by region before processing. Use date partitions (YYYY/MM/DD) for efficient queries. Max 1000 records per batch."
                />
              </Form.Item>
            </>
          )}
        </Form>
      </Modal>
    </div>
  );
}

export default DataSourcesPage;
