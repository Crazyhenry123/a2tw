import React, { useMemo, useState } from 'react';
import {
  Badge, Button, Card, Checkbox, Col, Descriptions, Drawer, Form, Input, List, Modal, Popconfirm,
  Row, Select, Space, Spin, Statistic, Tabs, Tag, Typography, message,
} from 'antd';
import {
  PlusOutlined, DeleteOutlined, KeyOutlined, ReloadOutlined, InfoCircleOutlined,
  CloudServerOutlined, DatabaseOutlined, HddOutlined, RobotOutlined,
  FolderOpenOutlined, ExperimentOutlined, LockOutlined, ThunderboltOutlined,
  ApiOutlined, SafetyCertificateOutlined, MessageOutlined, SearchOutlined,
} from '@ant-design/icons';
import { PageHeader, StatusBadge } from '@a2tw/design-system';
import {
  useCredentials, useCreateCredential, useDeleteCredential,
  useBedrockModels, useScanResources, useResources,
} from '@a2tw/api-client';

const { Text, Title, Paragraph } = Typography;

const AWS_REGIONS = [
  { value: 'us-east-1', label: 'US East (N. Virginia)' },
  { value: 'us-east-2', label: 'US East (Ohio)' },
  { value: 'us-west-1', label: 'US West (N. California)' },
  { value: 'us-west-2', label: 'US West (Oregon)' },
  { value: 'eu-west-1', label: 'EU (Ireland)' },
  { value: 'eu-central-1', label: 'EU (Frankfurt)' },
  { value: 'ap-northeast-1', label: 'Asia Pacific (Tokyo)' },
  { value: 'ap-southeast-1', label: 'Asia Pacific (Singapore)' },
];

// Resource type → display config
const RESOURCE_META: Record<string, { label: string; icon: React.ReactNode; color: string }> = {
  s3_bucket:          { label: 'S3 Bucket',             icon: <FolderOpenOutlined />,        color: '#52c41a' },
  dynamodb_table:     { label: 'DynamoDB Table',        icon: <HddOutlined />,               color: '#722ed1' },
  bedrock_model:      { label: 'Foundation Model',      icon: <RobotOutlined />,              color: '#eb2f96' },
  knowledge_base:     { label: 'Knowledge Base',        icon: <CloudServerOutlined />,        color: '#13c2c2' },
  bedrock_agent:      { label: 'Bedrock Agent',         icon: <RobotOutlined />,              color: '#2f54eb' },
  bedrock_guardrail:  { label: 'Guardrail',             icon: <SafetyCertificateOutlined />,  color: '#faad14' },
  lambda_function:    { label: 'Lambda Function',       icon: <ThunderboltOutlined />,        color: '#fa8c16' },
  secret:             { label: 'Secret',                icon: <LockOutlined />,               color: '#8c8c8c' },
  sqs_queue:          { label: 'SQS Queue',             icon: <MessageOutlined />,            color: '#597ef7' },
  rds_instance:       { label: 'RDS Instance',          icon: <DatabaseOutlined />,           color: '#1677ff' },
  rds_cluster:        { label: 'Aurora Cluster',        icon: <DatabaseOutlined />,           color: '#1677ff' },
  ec2_instance:       { label: 'EC2 Instance',          icon: <CloudServerOutlined />,        color: '#389e0d' },
  ecs_cluster:        { label: 'ECS Cluster',           icon: <CloudServerOutlined />,        color: '#08979c' },
  ecs_service:        { label: 'ECS Service',           icon: <CloudServerOutlined />,        color: '#08979c' },
  opensearch_domain:  { label: 'OpenSearch Domain',     icon: <DatabaseOutlined />,           color: '#9254de' },
  glue_database:      { label: 'Glue Database',         icon: <ExperimentOutlined />,         color: '#fa8c16' },
};

// Category colors and icons
const CATEGORY_META: Record<string, { icon: React.ReactNode; color: string }> = {
  'LLM':        { icon: <RobotOutlined />,              color: '#eb2f96' },
  'Knowledge':  { icon: <CloudServerOutlined />,        color: '#13c2c2' },
  'AI Agent':   { icon: <RobotOutlined />,              color: '#2f54eb' },
  'Storage':    { icon: <FolderOpenOutlined />,         color: '#52c41a' },
  'Database':   { icon: <DatabaseOutlined />,           color: '#1677ff' },
  'Compute':    { icon: <ThunderboltOutlined />,        color: '#fa8c16' },
  'Security':   { icon: <SafetyCertificateOutlined />,  color: '#faad14' },
  'Messaging':  { icon: <MessageOutlined />,            color: '#597ef7' },
};

// Category display order
const CATEGORY_ORDER = ['LLM', 'Knowledge', 'AI Agent', 'Database', 'Storage', 'Compute', 'Security', 'Messaging'];

// ── Inline filter + search panel for each resource tab ──
function ResourceTabContent({
  items,
  search,
  onSearchChange,
  selectedSubcategories,
  onSubcategoriesChange,
  renderItem,
}: {
  items: any[];
  search: string;
  onSearchChange: (v: string) => void;
  selectedSubcategories: string[];
  onSubcategoriesChange: (v: string[]) => void;
  renderItem: (r: any) => React.ReactNode;
}) {
  // Collect unique subcategories with counts
  const subcatCounts = useMemo(() => {
    const map: Record<string, number> = {};
    items.forEach((r) => {
      const sc = r.subcategory || r.resource_type;
      map[sc] = (map[sc] || 0) + 1;
    });
    return Object.entries(map).sort(([a], [b]) => a.localeCompare(b));
  }, [items]);

  // Filter items
  const filtered = useMemo(() => {
    let result = items;
    if (selectedSubcategories.length > 0) {
      result = result.filter((r) => {
        const sc = r.subcategory || r.resource_type;
        return selectedSubcategories.includes(sc);
      });
    }
    if (search.trim()) {
      const q = search.toLowerCase();
      result = result.filter(
        (r) =>
          (r.name || '').toLowerCase().includes(q) ||
          (r.summary || '').toLowerCase().includes(q) ||
          (r.subcategory || '').toLowerCase().includes(q) ||
          (r.arn || '').toLowerCase().includes(q),
      );
    }
    return result;
  }, [items, selectedSubcategories, search]);

  return (
    <div>
      {/* Search bar */}
      <Input
        placeholder="Search by name, summary, or ARN..."
        prefix={<SearchOutlined style={{ color: '#bfbfbf' }} />}
        allowClear
        value={search}
        onChange={(e) => onSearchChange(e.target.value)}
        style={{ marginBottom: 12, maxWidth: 420 }}
      />

      {/* Subcategory checkbox filters */}
      {subcatCounts.length > 1 && (
        <div style={{ marginBottom: 12 }}>
          <Checkbox.Group
            value={selectedSubcategories}
            onChange={(vals) => onSubcategoriesChange(vals as string[])}
          >
            <Space wrap size={[4, 4]}>
              {subcatCounts.map(([sc, count]) => (
                <Checkbox key={sc} value={sc} style={{ fontSize: 12 }}>
                  {sc} ({count})
                </Checkbox>
              ))}
            </Space>
          </Checkbox.Group>
        </div>
      )}

      {/* Filtered count */}
      {(search || selectedSubcategories.length > 0) && (
        <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 8 }}>
          Showing {filtered.length} of {items.length} resources
          {selectedSubcategories.length > 0 && (
            <Button type="link" size="small" onClick={() => onSubcategoriesChange([])}>
              Clear filters
            </Button>
          )}
        </Text>
      )}

      <List dataSource={filtered} renderItem={renderItem} size="small" split />
    </div>
  );
}

function CredentialsPage() {
  const [modalOpen, setModalOpen] = useState(false);
  const [detailDrawer, setDetailDrawer] = useState<any>(null);
  const [form] = Form.useForm();
  const [resourceSearch, setResourceSearch] = useState('');
  const [selectedSubcategories, setSelectedSubcategories] = useState<string[]>([]);

  const { data: credentialsData, isLoading: credLoading } = useCredentials();
  const { data: modelsData, isLoading: modelsLoading } = useBedrockModels();
  const createCredential = useCreateCredential();
  const deleteCredential = useDeleteCredential();
  const scanResources = useScanResources();
  const { data: resourcesData, isLoading: resourcesLoading, refetch: refetchResources } = useResources();

  const credentials = credentialsData?.items ?? [];
  const models = modelsData?.models ?? [];
  const allResources: any[] = (resourcesData as any)?.resources ?? [];
  const scannedAt = (resourcesData as any)?.scanned_at;

  // Group by category (from backend data)
  const byCategory = allResources.reduce<Record<string, any[]>>((acc, r) => {
    const cat = r.category || 'Other';
    if (!acc[cat]) acc[cat] = [];
    acc[cat].push(r);
    return acc;
  }, {});

  // Group by type
  const byType = allResources.reduce<Record<string, any[]>>((acc, r) => {
    const t = r.resource_type || 'unknown';
    if (!acc[t]) acc[t] = [];
    acc[t].push(r);
    return acc;
  }, {});

  const handleCreate = async () => {
    try {
      const values = await form.validateFields();
      const cred = await createCredential.mutateAsync(values);
      message.success('Credential added');
      form.resetFields();
      setModalOpen(false);
      try {
        await scanResources.mutateAsync(cred.id);
        message.info('Scanning resources...');
        setTimeout(() => refetchResources(), 3000);
      } catch { /* best-effort */ }
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.message || 'Failed to create credential');
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await deleteCredential.mutateAsync(id);
      message.success('Credential deleted');
      refetchResources();
    } catch {
      message.error('Failed to delete credential');
    }
  };

  const handleRescan = () => {
    const credId = credentials.length > 0 ? credentials[0].id : '';
    scanResources.mutate(credId, {
      onSuccess: (data: any) => {
        const count = data?.resource_count ?? 0;
        message.success(`Scan complete — ${count} resources found`);
        refetchResources();
      },
      onError: () => {
        message.error('Scan failed');
      },
    });
  };

  // Human-readable resource name
  const getTypeLabel = (type: string) => RESOURCE_META[type]?.label || type.replace(/_/g, ' ');
  const getTypeIcon = (type: string) => RESOURCE_META[type]?.icon || <ApiOutlined />;
  const getTypeColor = (type: string) => RESOURCE_META[type]?.color || '#8c8c8c';

  // Category summary cards with subcategory breakdown
  const categoryCounts = CATEGORY_ORDER.map((cat) => {
    const items = byCategory[cat] || [];
    const subcats = items.reduce<Record<string, number>>((acc, r) => {
      const sc = r.subcategory || r.resource_type;
      acc[sc] = (acc[sc] || 0) + 1;
      return acc;
    }, {});
    return {
      category: cat,
      count: items.length,
      subcategories: subcats,
    };
  }).filter((c) => c.count > 0);

  // Render a resource card for the list view
  const renderResourceItem = (r: any) => {
    const meta = RESOURCE_META[r.resource_type];
    return (
      <List.Item
        key={r.arn || r.name}
        style={{ cursor: 'pointer', padding: '12px 16px' }}
        onClick={() => setDetailDrawer(r)}
      >
        <List.Item.Meta
          avatar={
            <div style={{
              width: 40, height: 40, borderRadius: 8,
              background: `${getTypeColor(r.resource_type)}15`,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              fontSize: 18, color: getTypeColor(r.resource_type),
            }}>
              {getTypeIcon(r.resource_type)}
            </div>
          }
          title={
            <Space>
              <Text strong>{r.name}</Text>
              {r.subcategory && (
                <Tag color={getTypeColor(r.resource_type)} style={{ fontSize: 11 }}>
                  {r.subcategory}
                </Tag>
              )}
              {r.region && r.region !== 'global' && <Tag style={{ fontSize: 11 }}>{r.region}</Tag>}
            </Space>
          }
          description={
            <Text type="secondary" style={{ fontSize: 13 }}>
              {r.summary || '—'}
            </Text>
          }
        />
        <InfoCircleOutlined style={{ color: '#bfbfbf' }} />
      </List.Item>
    );
  };

  // Detail drawer content
  const renderDetailDrawer = () => {
    if (!detailDrawer) return null;
    const r = detailDrawer;
    const meta = RESOURCE_META[r.resource_type];
    const details = r.details || {};

    return (
      <Drawer
        title={
          <Space>
            <span style={{ color: getTypeColor(r.resource_type), fontSize: 20 }}>
              {getTypeIcon(r.resource_type)}
            </span>
            {r.name}
          </Space>
        }
        open={!!detailDrawer}
        onClose={() => setDetailDrawer(null)}
        width={480}
      >
        <Descriptions column={1} size="small" bordered>
          <Descriptions.Item label="Type">
            <Tag color={getTypeColor(r.resource_type)}>{getTypeLabel(r.resource_type)}</Tag>
          </Descriptions.Item>
          <Descriptions.Item label="Category">
            <Tag>{r.category || 'Other'}</Tag>
          </Descriptions.Item>
          {r.summary && (
            <Descriptions.Item label="Summary">
              <Text>{r.summary}</Text>
            </Descriptions.Item>
          )}
          {r.region && (
            <Descriptions.Item label="Region">
              <Tag color="blue">{r.region}</Tag>
            </Descriptions.Item>
          )}
          {r.arn && (
            <Descriptions.Item label="ARN">
              <Text copyable style={{ fontSize: 12, wordBreak: 'break-all' }}>{r.arn}</Text>
            </Descriptions.Item>
          )}
        </Descriptions>

        {Object.keys(details).length > 0 && (
          <>
            <Title level={5} style={{ marginTop: 20, marginBottom: 12 }}>Details</Title>
            <Descriptions column={1} size="small" bordered>
              {Object.entries(details).map(([key, value]) => {
                // Skip internal/complex fields
                if (value === null || value === undefined) return null;
                if (Array.isArray(value) && value.length === 0) return null;

                // Human-readable key name
                const label = key
                  .replace(/_/g, ' ')
                  .replace(/\b\w/g, (c) => c.toUpperCase())
                  .replace('Kb ', 'KB ')
                  .replace('Arn', 'ARN')
                  .replace('Id', 'ID')
                  .replace('Url', 'URL');

                // Format value based on type
                let display: React.ReactNode;
                if (typeof value === 'boolean') {
                  display = <Tag color={value ? 'success' : 'default'}>{value ? 'Yes' : 'No'}</Tag>;
                } else if (key === 'status') {
                  const statusColors: Record<string, string> = {
                    ACTIVE: 'success', READY: 'success', AVAILABLE: 'success',
                    CREATING: 'processing', UPDATING: 'processing', IN_PROGRESS: 'processing',
                    FAILED: 'error', DELETING: 'warning',
                  };
                  display = <Tag color={statusColors[String(value)] || 'default'}>{String(value)}</Tag>;
                } else if (key.includes('count') || key.includes('size_bytes') || key === 'memory_mb' || key === 'timeout_seconds') {
                  display = <Text>{typeof value === 'number' ? value.toLocaleString() : String(value)}</Text>;
                } else if (Array.isArray(value)) {
                  if (typeof value[0] === 'string') {
                    display = <Space wrap>{value.map((v: string, i: number) => <Tag key={i}>{v}</Tag>)}</Space>;
                  } else {
                    // Array of objects (e.g. data_sources, key_schema)
                    display = (
                      <div>
                        {value.map((item: any, i: number) => (
                          <div key={i} style={{ marginBottom: 4 }}>
                            {Object.entries(item).map(([k, v]) => (
                              <Tag key={k} style={{ marginBottom: 2 }}>{`${k}: ${v}`}</Tag>
                            ))}
                          </div>
                        ))}
                      </div>
                    );
                  }
                } else {
                  display = <Text style={{ wordBreak: 'break-all' }}>{String(value)}</Text>;
                }

                return (
                  <Descriptions.Item key={key} label={label}>
                    {display}
                  </Descriptions.Item>
                );
              })}
            </Descriptions>
          </>
        )}
      </Drawer>
    );
  };

  return (
    <div>
      <PageHeader
        title="Credentials & Resources"
        subtitle="Manage AWS credentials and discover resources available for AI systems"
        extra={
          <Space>
            {scannedAt && (
              <Text type="secondary" style={{ fontSize: 12 }}>
                Last scan: {new Date(scannedAt).toLocaleTimeString()}
              </Text>
            )}
            <Button icon={<ReloadOutlined />} onClick={handleRescan} loading={scanResources.isPending}>
              Scan Resources
            </Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setModalOpen(true)}>
              Add Credential
            </Button>
          </Space>
        }
      />

      {/* ── Credential Profiles ── */}
      <Title level={5} style={{ marginBottom: 12 }}><KeyOutlined style={{ marginRight: 8 }} />Credential Profiles</Title>
      <Row gutter={[16, 16]} style={{ marginBottom: 24 }}>
        {credentials.map((cred) => (
          <Col xs={24} sm={12} lg={8} key={cred.id}>
            <Card size="small" hoverable
              title={<Space><KeyOutlined />{cred.name}</Space>}
              extra={
                <Popconfirm
                  title="Delete credential?"
                  description="Resources will disappear on next scan."
                  onConfirm={() => handleDelete(cred.id)}
                  okText="Delete" okButtonProps={{ danger: true }}
                >
                  <Button type="text" danger icon={<DeleteOutlined />} size="small" />
                </Popconfirm>
              }
            >
              <Descriptions column={1} size="small" colon={false}>
                <Descriptions.Item label="Provider"><Tag>{cred.provider.toUpperCase()}</Tag></Descriptions.Item>
                <Descriptions.Item label="Access Key"><Text code>{cred.masked_key}</Text></Descriptions.Item>
                <Descriptions.Item label="Region"><Tag color="blue">{cred.region}</Tag></Descriptions.Item>
                <Descriptions.Item label="Status">
                  <Tag color={cred.status === 'active' || cred.status === 'valid' ? 'success' : 'default'}>{cred.status}</Tag>
                </Descriptions.Item>
              </Descriptions>
            </Card>
          </Col>
        ))}
        {credentials.length === 0 && !credLoading && (
          <Col span={24}>
            <Card style={{ textAlign: 'center', padding: 24 }}>
              <KeyOutlined style={{ fontSize: 32, color: '#bfbfbf', marginBottom: 8 }} />
              <br />
              <Text type="secondary">No credentials configured. Add one to discover your AWS resources.</Text>
            </Card>
          </Col>
        )}
      </Row>

      {/* ── Category Overview ── */}
      {(allResources.length > 0 || resourcesLoading) && (
        <>
          <Title level={5} style={{ marginBottom: 12 }}>
            <CloudServerOutlined style={{ marginRight: 8 }} />
            Discovered Resources
            <Tag style={{ marginLeft: 8 }}>{allResources.length} total</Tag>
          </Title>
          <Row gutter={[12, 12]} style={{ marginBottom: 24 }}>
            {categoryCounts.map(({ category, count, subcategories }) => {
              const catMeta = CATEGORY_META[category];
              return (
                <Col xs={12} sm={8} lg={4} key={category}>
                  <Card size="small" hoverable style={{ textAlign: 'center' }}>
                    <div style={{ color: catMeta?.color || '#8c8c8c', fontSize: 22, marginBottom: 4 }}>
                      {catMeta?.icon || <ApiOutlined />}
                    </div>
                    <Statistic title={category} value={count} valueStyle={{ fontSize: 20 }} />
                  </Card>
                </Col>
              );
            })}
          </Row>
        </>
      )}

      {/* ── Tabbed Resource List by Category ── */}
      {(allResources.length > 0 || resourcesLoading) && (
        <Card style={{ marginBottom: 24 }}>
          <Tabs
            defaultActiveKey="all"
            onChange={() => { setResourceSearch(''); setSelectedSubcategories([]); }}
            items={[
              {
                key: 'all',
                label: <Space><ApiOutlined />All Resources ({allResources.length})</Space>,
                children: resourcesLoading ? <Spin /> : (
                  <ResourceTabContent
                    items={allResources}
                    search={resourceSearch}
                    onSearchChange={setResourceSearch}
                    selectedSubcategories={selectedSubcategories}
                    onSubcategoriesChange={setSelectedSubcategories}
                    renderItem={renderResourceItem}
                  />
                ),
              },
              ...CATEGORY_ORDER
                .filter((cat) => (byCategory[cat] || []).length > 0)
                .map((cat) => {
                  const catMeta = CATEGORY_META[cat];
                  const items = byCategory[cat] || [];
                  return {
                    key: cat,
                    label: (
                      <Space>
                        <span style={{ color: catMeta?.color }}>{catMeta?.icon || <ApiOutlined />}</span>
                        {cat}
                        <Badge count={items.length} style={{ backgroundColor: catMeta?.color || '#8c8c8c' }} />
                      </Space>
                    ),
                    children: (
                      <ResourceTabContent
                        items={items}
                        search={resourceSearch}
                        onSearchChange={setResourceSearch}
                        selectedSubcategories={selectedSubcategories}
                        onSubcategoriesChange={setSelectedSubcategories}
                        renderItem={renderResourceItem}
                      />
                    ),
                  };
                }),
            ]}
          />
        </Card>
      )}

      {/* ── Empty state ── */}
      {allResources.length === 0 && !resourcesLoading && (
        <Card style={{ textAlign: 'center', padding: 32, marginBottom: 24 }}>
          <CloudServerOutlined style={{ fontSize: 40, color: '#bfbfbf', marginBottom: 12 }} />
          <br />
          <Text type="secondary">No resources discovered yet. Click "Scan Resources" to find AWS resources.</Text>
        </Card>
      )}

      {/* ── Detail Drawer ── */}
      {renderDetailDrawer()}

      {/* ── Create Credential Modal ── */}
      <Modal
        title="Add AWS Credential"
        open={modalOpen}
        onOk={handleCreate}
        onCancel={() => { form.resetFields(); setModalOpen(false); }}
        confirmLoading={createCredential.isPending}
        okText="Add Credential"
        destroyOnClose
        width={480}
      >
        <Form form={form} layout="vertical" initialValues={{ provider: 'aws', region: 'us-east-1' }} style={{ marginTop: 16 }}>
          <Form.Item name="name" label="Profile Name" rules={[{ required: true, message: 'Enter a name to identify this credential' }]}>
            <Input placeholder="e.g. Production, Analytics, Dev Account" />
          </Form.Item>
          <Form.Item name="provider" label="Provider" rules={[{ required: true }]}>
            <Select options={[{ value: 'aws', label: 'Amazon Web Services' }, { value: 'azure', label: 'Microsoft Azure' }, { value: 'gcp', label: 'Google Cloud' }]} />
          </Form.Item>
          <Form.Item name="access_key_id" label="Access Key ID" rules={[
            { required: true, message: 'Enter your access key ID' },
            { pattern: /^AKIA[A-Z0-9]{16}$/, message: 'Must start with AKIA followed by 16 alphanumeric characters' },
          ]}>
            <Input placeholder="AKIA..." />
          </Form.Item>
          <Form.Item name="secret_access_key" label="Secret Access Key" rules={[{ required: true, message: 'Enter your secret key' }]}>
            <Input.Password placeholder="Secret access key" />
          </Form.Item>
          <Form.Item name="region" label="Default Region" rules={[{ required: true }]}>
            <Select options={AWS_REGIONS} showSearch optionFilterProp="label" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}

export default CredentialsPage;
