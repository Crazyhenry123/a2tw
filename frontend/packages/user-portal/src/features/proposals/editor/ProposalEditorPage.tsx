import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import axios from 'axios';
import { useParams, useNavigate } from 'react-router-dom';
import {
  Alert,
  Button,
  Card,
  Col,
  Input,
  Modal,
  Row,
  Space,
  Spin,
  Tabs,
  Tag,
  Typography,
  message,
} from 'antd';
import {
  CheckCircleOutlined,
  SaveOutlined,
  ScanOutlined,
  WarningOutlined,
} from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';
import {
  useProposalV2,
  useUpdateProposalV2,
  useScanProposalV2,
  useConfirmProposalV2,
  extractV2,
  type ProposalV2,
  type ScanFinding,
  type ConfirmError,
} from '@a2tw/api-client';
import { useAppStore } from '../../../app/store';

import { AgentsFormSection } from './AgentsFormSection';
import { TopologySection } from './TopologySection';
import { RuntimeConfigSection } from './RuntimeConfigSection';
import { AdvancedJsonTab } from './AdvancedJsonTab';
import { ScannerPanel } from './ScannerPanel';

const { Text, Title, Paragraph } = Typography;

/**
 * Debounce hook that fires `cb` after `delay` ms of no changes to `dep`.
 * Accepts an optional cancel ref so a manual save can cancel the pending
 * timer and avoid a duplicate PUT.
 */
function useDebouncedEffect(
  cb: () => void,
  delay: number,
  deps: unknown[],
  cancelRef?: React.MutableRefObject<(() => void) | null>,
) {
  useEffect(() => {
    const handle = setTimeout(cb, delay);
    if (cancelRef) {
      cancelRef.current = () => clearTimeout(handle);
    }
    return () => clearTimeout(handle);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, delay]);
}

export function ProposalEditorPage() {
  const { workspaceId, proposalId } = useParams<{ workspaceId: string; proposalId: string }>();
  const navigate = useNavigate();
  const user = useAppStore((s) => s.user);
  const isGlobalAdmin = user?.role === 'global_admin' || user?.role_level === 0;

  const { data: envelope, isLoading, error } = useProposalV2(proposalId);
  const updateMutation = useUpdateProposalV2();
  const scanMutation = useScanProposalV2();
  const confirmMutation = useConfirmProposalV2();

  // Working copy of the proposal (form state)
  const [draft, setDraft] = useState<ProposalV2 | null>(null);
  const [findings, setFindings] = useState<ScanFinding[]>([]);
  const [lastScanAt, setLastScanAt] = useState<Date | null>(null);
  const [activeTab, setActiveTab] = useState<'form' | 'json'>('form');
  const [confirmModalOpen, setConfirmModalOpen] = useState(false);
  const [forceModalOpen, setForceModalOpen] = useState(false);
  const [forceTyped, setForceTyped] = useState('');
  const [workspaceName, setWorkspaceName] = useState('');

  // Initialize draft from server envelope
  useEffect(() => {
    if (envelope && !draft) {
      const v2 = extractV2(envelope);
      if (v2) setDraft(v2);
    }
  }, [envelope, draft]);

  // Look up workspace name for the force-confirm modal and breadcrumbs.
  useEffect(() => {
    // Best-effort — we rely on draft.workspace_id. Workspace name fetched lazily.
    setWorkspaceName(workspaceId ?? '');
  }, [workspaceId]);

  // Registry of form field elements for path → scroll
  const fieldRefs = useRef<Map<string, HTMLElement | null>>(new Map());
  const registerField = useCallback((path: string, el: HTMLElement | null) => {
    if (!fieldRefs.current) return;
    if (el) fieldRefs.current.set(path, el);
    else fieldRefs.current.delete(path);
  }, []);

  const jumpToPath = useCallback((path: string) => {
    if (activeTab !== 'form') setActiveTab('form');
    const norm = path.replace(/^\$\.?/, '');
    // Try exact, then walk up segments until we find a registered element
    const segments = norm.split('.');
    for (let i = segments.length; i > 0; i -= 1) {
      const candidate = segments.slice(0, i).join('.');
      const el = fieldRefs.current.get(candidate);
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
        el.style.outline = '2px solid #faad14';
        el.style.outlineOffset = '2px';
        setTimeout(() => {
          el.style.outline = '';
          el.style.outlineOffset = '';
        }, 1500);
        return;
      }
    }
    message.info(`Field "${path}" is not visible in the form`);
  }, [activeTab]);

  // ── Scan ──
  const runScan = useCallback(async () => {
    if (!proposalId) return;
    try {
      const result = await scanMutation.mutateAsync(proposalId);
      setFindings(result);
      setLastScanAt(new Date());
    } catch (e) {
      message.error('Scan failed');
    }
  }, [proposalId, scanMutation]);

  // Scan on mount
  useEffect(() => {
    if (proposalId && envelope && !lastScanAt) {
      runScan();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [proposalId, envelope]);

  // Debounced scan 2s after last edit
  useDebouncedEffect(
    () => {
      if (draft && proposalId && lastScanAt) {
        runScan();
      }
    },
    2000,
    [draft]
  );

  // ── Save (auto, on blur, 1s debounce) ──
  const hasUnsavedChanges = useRef(false);
  const autoSaveCancel = useRef<(() => void) | null>(null);
  useEffect(() => {
    hasUnsavedChanges.current = true;
  }, [draft]);

  // Browser-level navigation guard: if the user hits reload or closes
  // the tab while there are pending edits (1s autosave debounce not
  // yet fired), block with the native confirm dialog. In-app
  // navigation via react-router is not blocked here; autosave catches
  // up in <1s on typical round-trips.
  useEffect(() => {
    const handler = (e: BeforeUnloadEvent) => {
      if (hasUnsavedChanges.current) {
        e.preventDefault();
        // Most modern browsers ignore the message but require
        // returnValue to be set to trigger the prompt at all.
        e.returnValue = '';
      }
    };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, []);

  useDebouncedEffect(
    () => {
      if (!draft || !proposalId) return;
      if (!hasUnsavedChanges.current) return;
      // Only save if draft differs from server snapshot
      const snap = envelope ? extractV2(envelope) : null;
      if (snap && JSON.stringify(snap) === JSON.stringify(draft)) {
        hasUnsavedChanges.current = false;
        return;
      }
      updateMutation
        .mutateAsync({ proposalId, body: draft })
        .then(() => {
          hasUnsavedChanges.current = false;
        })
        .catch(() => {
          // non-blocking; user can retry
        });
    },
    1000,
    [draft],
    autoSaveCancel,
  );

  const handleManualSave = async () => {
    if (!draft || !proposalId) return;
    // Cancel any pending debounced autosave so we don't race and send two
    // PUTs for the same draft.
    autoSaveCancel.current?.();
    try {
      await updateMutation.mutateAsync({ proposalId, body: draft });
      message.success('Saved');
      hasUnsavedChanges.current = false;
    } catch {
      message.error('Save failed');
    }
  };

  // ── Confirm ──
  const criticalCount = findings.filter((f) => f.severity === 'critical').length;
  const warnCount = findings.filter((f) => f.severity === 'warn').length;
  const confirmDisabled = criticalCount > 0 && !isGlobalAdmin;

  const doConfirm = async (force: boolean = false) => {
    if (!proposalId) return;
    // Cancel any pending debounced autosave AND await any in-flight
    // updateMutation before confirming. Otherwise a 1s-pending save
    // races the /confirm call: the confirm validates against a stale
    // server-side draft and the scanner re-surfaces findings the user
    // already fixed locally.
    autoSaveCancel.current?.();
    if (hasUnsavedChanges.current && draft) {
      try {
        await updateMutation.mutateAsync({ proposalId, body: draft });
        hasUnsavedChanges.current = false;
      } catch (e: unknown) {
        // Surface the real HTTP detail instead of a generic toast —
        // previously a 405 on PUT (pre-endpoint-existed) showed as a
        // terse "Save failed" with no way for the user to act on it.
        const detail = (() => {
          if (axios.isAxiosError(e)) {
            const data = e.response?.data as { detail?: unknown } | undefined;
            if (typeof data?.detail === 'string') return data.detail;
            if (e.response?.status) return `HTTP ${e.response.status}: ${e.message}`;
            return e.message;
          }
          return 'Save failed for an unknown reason.';
        })();
        message.error(`Cannot confirm — save failed: ${detail}`);
        return;
      }
    }
    try {
      await confirmMutation.mutateAsync({ proposalId, force });
      message.success('Proposal confirmed');
      setConfirmModalOpen(false);
      setForceModalOpen(false);
      setForceTyped('');
      // Navigate straight to the package page. PackageReviewPage's own
      // effect resolves (or kicks off) the build, and now shows proper
      // progress during the synchronous /packages/build call — no point
      // sitting on a placeholder polling for a proposal status that the
      // backend never emits (`packaged` etc. aren't in the enum).
      if (workspaceId) {
        navigate(`/workspaces/${workspaceId}/proposals/${proposalId}/package`);
      }
      // If workspaceId is missing the route wouldn't have matched in
      // the first place — no fallback branch needed.
    } catch (e: unknown) {
      const err = e as { status?: number; data?: ConfirmError };
      if (err?.status === 400 && Array.isArray(err.data?.findings)) {
        setFindings(err.data.findings!);
        message.error('Cannot confirm — critical findings remain');
        setConfirmModalOpen(false);
      } else {
        message.error(err?.data?.detail ?? 'Failed to confirm');
      }
    }
  };

  const handleConfirmClick = () => {
    if (criticalCount > 0 && isGlobalAdmin) {
      setForceModalOpen(true);
      return;
    }
    if (warnCount > 0) {
      setConfirmModalOpen(true);
      return;
    }
    doConfirm(false);
  };

  if (error) {
    return (
      <div style={{ padding: 24 }}>
        <Alert type="error" message="Failed to load proposal" showIcon />
      </div>
    );
  }

  if (isLoading || !draft) {
    return (
      <div style={{ padding: 48, textAlign: 'center' }}>
        <Spin size="large" />
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title={`Edit proposal v${draft.version}`}
        subtitle={`System type: ${draft.system_type}`}
        breadcrumbs={[
          { title: 'Home', href: '/' },
          { title: 'Workspaces', href: '/workspaces' },
          { title: workspaceId ?? 'Workspace', href: `/workspaces/${workspaceId}` },
          { title: 'Edit proposal' },
        ]}
      />

      {draft.status === 'confirmed' && (
        <Alert
          style={{ marginBottom: 12 }}
          type="info"
          showIcon
          message="This proposal is already confirmed. Saving edits stores a new revision; click Confirm & Build again to rebuild the package — a signed package reverts to 'built' and needs another sign."
        />
      )}

      <Row gutter={12}>
        <Col span={17}>
          <Tabs
            activeKey={activeTab}
            onChange={(k) => setActiveTab(k as 'form' | 'json')}
            items={[
              {
                key: 'form',
                label: 'Form',
                children: (
                  <Space direction="vertical" size={12} style={{ width: '100%' }}>
                    <Card size="small" title="Overview">
                      <Paragraph style={{ marginBottom: 0 }} data-testid="editor-description">
                        {draft.description || (
                          <Text type="secondary">No description. Ask the Expert Agent.</Text>
                        )}
                      </Paragraph>
                      <Space style={{ marginTop: 8 }} wrap>
                        <Tag color="blue">{draft.system_type}</Tag>
                        <Tag>{draft.status}</Tag>
                        <Tag>v{draft.version}</Tag>
                      </Space>
                    </Card>

                    <AgentsFormSection
                      workspaceId={workspaceId ?? draft.workspace_id}
                      agents={draft.agents}
                      onChange={(agents) => setDraft({ ...draft, agents })}
                      findings={findings}
                      registerField={registerField}
                    />

                    <TopologySection
                      topology={draft.topology}
                      agents={draft.agents}
                      onChange={(topology) => setDraft({ ...draft, topology })}
                      findings={findings}
                      registerField={registerField}
                    />

                    <RuntimeConfigSection
                      runtime={draft.runtime_config}
                      onChange={(runtime_config) => setDraft({ ...draft, runtime_config })}
                      findings={findings}
                      registerField={registerField}
                      workspaceId={workspaceId ?? draft.workspace_id}
                    />
                  </Space>
                ),
              },
              {
                key: 'json',
                label: 'Advanced JSON',
                children: (
                  <AdvancedJsonTab
                    value={draft}
                    onApply={(next) => {
                      setDraft(next);
                      message.success('JSON applied to form');
                    }}
                  />
                ),
              },
            ]}
          />
        </Col>
        <Col span={7}>
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Card size="small">
              <Space direction="vertical" style={{ width: '100%' }}>
                <Button
                  icon={<SaveOutlined />}
                  block
                  onClick={handleManualSave}
                  loading={updateMutation.isPending}
                  data-testid="editor-save"
                >
                  Save
                </Button>
                <Button
                  icon={<ScanOutlined />}
                  block
                  onClick={runScan}
                  loading={scanMutation.isPending}
                  data-testid="editor-scan"
                >
                  Scan
                </Button>
                <Button
                  type="primary"
                  icon={<CheckCircleOutlined />}
                  block
                  onClick={handleConfirmClick}
                  disabled={confirmDisabled}
                  loading={confirmMutation.isPending}
                  data-testid="editor-confirm"
                >
                  Confirm proposal
                </Button>
                {confirmDisabled && (
                  <Text type="warning">
                    <WarningOutlined /> {criticalCount} critical finding
                    {criticalCount === 1 ? '' : 's'} must be resolved.
                  </Text>
                )}
              </Space>
            </Card>

            <ScannerPanel
              findings={findings}
              isLoading={scanMutation.isPending}
              onRescan={runScan}
              onJumpToPath={jumpToPath}
              lastRunAt={lastScanAt}
            />
          </Space>
        </Col>
      </Row>

      {/* Warn-confirm modal */}
      <Modal
        open={confirmModalOpen}
        onCancel={() => setConfirmModalOpen(false)}
        onOk={() => doConfirm(false)}
        okText="Confirm anyway"
        title="Confirm with warnings?"
        confirmLoading={confirmMutation.isPending}
      >
        <Text>The scanner reported {warnCount} warning{warnCount === 1 ? '' : 's'}:</Text>
        <ul style={{ maxHeight: 280, overflowY: 'auto', marginTop: 8 }}>
          {findings
            .filter((f) => f.severity === 'warn')
            .map((f, i) => (
              <li key={i} data-testid="warn-modal-finding">
                <Tag color="orange">{f.code}</Tag> {f.message} <code>{f.path}</code>
              </li>
            ))}
        </ul>
      </Modal>

      {/* Force-confirm modal (admin only) */}
      <Modal
        open={forceModalOpen}
        onCancel={() => {
          setForceModalOpen(false);
          setForceTyped('');
        }}
        onOk={() => doConfirm(true)}
        okText="Force confirm"
        okButtonProps={{ danger: true, disabled: forceTyped !== workspaceName }}
        title={
          <Space>
            <WarningOutlined style={{ color: '#cf1322' }} />
            <span>Force confirm with critical findings</span>
          </Space>
        }
        confirmLoading={confirmMutation.isPending}
      >
        <Alert
          type="error"
          showIcon
          message={`${criticalCount} critical finding${criticalCount === 1 ? '' : 's'} will be bypassed.`}
          description="Only global admins may force-confirm. This action is audit-logged."
          style={{ marginBottom: 12 }}
        />
        <Text>Type the workspace identifier to proceed:</Text>
        <div style={{ marginTop: 4, marginBottom: 8 }}>
          <code>{workspaceName}</code>
        </div>
        <Input
          value={forceTyped}
          onChange={(e) => setForceTyped(e.target.value)}
          placeholder={workspaceName}
          data-testid="force-confirm-input"
        />
      </Modal>
    </div>
  );
}

export default ProposalEditorPage;
