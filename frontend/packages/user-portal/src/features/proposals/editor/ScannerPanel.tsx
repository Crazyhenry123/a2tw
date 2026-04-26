import React, { useMemo } from 'react';
import { Badge, Button, Card, Collapse, Empty, Space, Tag, Tooltip, Typography } from 'antd';
import {
  ExclamationCircleOutlined,
  InfoCircleOutlined,
  ReloadOutlined,
  WarningOutlined,
} from '@ant-design/icons';
import type { ScanFinding } from '@a2tw/api-client';

const { Text } = Typography;

interface ScannerPanelProps {
  findings: ScanFinding[];
  isLoading?: boolean;
  onRescan: () => void;
  onJumpToPath?: (path: string) => void;
  lastRunAt?: Date | null;
}

const SEVERITY_META: Record<
  ScanFinding['severity'],
  { color: string; icon: React.ReactNode; label: string; order: number }
> = {
  critical: {
    color: '#cf1322',
    icon: <ExclamationCircleOutlined />,
    label: 'Critical',
    order: 0,
  },
  warn: { color: '#d48806', icon: <WarningOutlined />, label: 'Warning', order: 1 },
  info: { color: '#1677ff', icon: <InfoCircleOutlined />, label: 'Info', order: 2 },
};

export function ScannerPanel({
  findings,
  isLoading,
  onRescan,
  onJumpToPath,
  lastRunAt,
}: ScannerPanelProps) {
  const grouped = useMemo(() => {
    const g: Record<ScanFinding['severity'], ScanFinding[]> = {
      critical: [],
      warn: [],
      info: [],
    };
    for (const f of findings) g[f.severity]?.push(f);
    return g;
  }, [findings]);

  const totals = {
    critical: grouped.critical.length,
    warn: grouped.warn.length,
    info: grouped.info.length,
  };

  return (
    <Card
      size="small"
      data-testid="scanner-panel"
      title={
        <Space>
          <span>Scanner</span>
          {totals.critical > 0 && (
            <Badge count={totals.critical} style={{ backgroundColor: SEVERITY_META.critical.color }} />
          )}
          {totals.warn > 0 && (
            <Badge count={totals.warn} style={{ backgroundColor: SEVERITY_META.warn.color }} />
          )}
          {totals.info > 0 && (
            <Badge count={totals.info} style={{ backgroundColor: SEVERITY_META.info.color }} />
          )}
        </Space>
      }
      extra={
        <Tooltip title={lastRunAt ? `Last run ${lastRunAt.toLocaleTimeString()}` : 'Not yet run'}>
          <Button
            size="small"
            icon={<ReloadOutlined />}
            onClick={onRescan}
            loading={isLoading}
            data-testid="scanner-rescan"
          >
            Re-scan
          </Button>
        </Tooltip>
      }
      styles={{ body: { maxHeight: 'calc(100vh - 260px)', overflowY: 'auto' } }}
    >
      {findings.length === 0 ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={
            isLoading ? 'Scanning…' : 'No findings. Proposal is clear.'
          }
        />
      ) : (
        <Collapse
          defaultActiveKey={Object.keys(grouped).filter((k) => grouped[k as ScanFinding['severity']].length > 0)}
          ghost
          size="small"
          items={(Object.keys(grouped) as Array<ScanFinding['severity']>)
            .filter((sev) => grouped[sev].length > 0)
            .sort((a, b) => SEVERITY_META[a].order - SEVERITY_META[b].order)
            .map((sev) => {
              const meta = SEVERITY_META[sev];
              return {
                key: sev,
                label: (
                  <Space>
                    <span style={{ color: meta.color }}>{meta.icon}</span>
                    <Text strong>{meta.label}</Text>
                    <Tag>{grouped[sev].length}</Tag>
                  </Space>
                ),
                children: (
                  <div
                    data-testid={`scanner-group-${sev}`}
                    style={{ display: 'flex', flexDirection: 'column', gap: 8 }}
                  >
                    {grouped[sev].map((f, i) => (
                      <FindingRow
                        key={`${f.code}-${i}`}
                        finding={f}
                        onJump={onJumpToPath}
                      />
                    ))}
                  </div>
                ),
              };
            })}
        />
      )}
    </Card>
  );
}

function FindingRow({
  finding,
  onJump,
}: {
  finding: ScanFinding;
  onJump?: (path: string) => void;
}) {
  const meta = SEVERITY_META[finding.severity];
  return (
    <div
      data-testid="scanner-finding"
      style={{
        borderLeft: `3px solid ${meta.color}`,
        paddingLeft: 8,
        background: 'var(--ant-color-fill-quaternary)',
        borderRadius: 4,
        paddingBlock: 6,
        paddingRight: 6,
      }}
    >
      <Space size={4} wrap>
        <Tag color={meta.color} style={{ marginRight: 0 }}>
          {finding.code}
        </Tag>
        {finding.path ? (
          <Button
            type="link"
            size="small"
            style={{ padding: 0, height: 'auto' }}
            onClick={() => onJump?.(finding.path)}
            data-testid="scanner-path-link"
          >
            <code style={{ fontSize: 12 }}>{finding.path}</code>
          </Button>
        ) : null}
      </Space>
      <div style={{ marginTop: 4, fontSize: 13, lineHeight: 1.5 }}>{finding.message}</div>
    </div>
  );
}

export default ScannerPanel;
