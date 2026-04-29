/**
 * PackageReviewPage — Phase 4.
 *
 * 3-pane layout for reviewing, editing, validating, and signing a
 * deployment package before it moves to deploy.
 *
 *   ┌─────────────────────────────────────────────────────────────┐
 *   │ TopBar: breadcrumb · hash · Save · Scan · Sign Off / Deploy │
 *   ├──────────────┬───────────────────────────────┬──────────────┤
 *   │  File Tree   │     Monaco Editor             │ Package Info │
 *   │              │                               │  · manifest  │
 *   │              │                               │  · sources   │
 *   │              │                               │  · plan      │
 *   │              ├───────────────────────────────┤              │
 *   │              │ Validation / Diff panel       │              │
 *   └──────────────┴───────────────────────────────┴──────────────┘
 */

import React, { useEffect, useMemo, useRef, useState } from 'react';
import axios from 'axios';
import { useNavigate, useParams, Link } from 'react-router-dom';
import {
  Alert, Button, Collapse, Descriptions, Popconfirm, Progress, Space,
  Spin, Steps, Tag, Tooltip, Typography, message, Empty,
} from 'antd';
import {
  CheckCircleTwoTone, CloseCircleTwoTone, RocketOutlined, SafetyCertificateOutlined,
  SaveOutlined, ThunderboltOutlined, FileSearchOutlined, LockOutlined,
  FolderOpenOutlined, InfoCircleOutlined,
} from '@ant-design/icons';
import Editor, { loader } from '@monaco-editor/react';
import ReactDiffViewer from 'react-diff-viewer-continued';
import {
  usePackage, usePackageFile, useUpdatePackageFile, useSignPackage,
  useBuildPackage, useValidatePackage, languageForPath, isBinaryPath,
  useRunEvaluation, useVerifyPackage, useLatestVerification,
  usePackageEscalationsForPkg,
  apiClient,
  type PackageDetail, type PackageManifestFile, type ValidationError,
  type EvalResult,
} from '@a2tw/api-client';
import { PageHeader, StatusBadge } from '@a2tw/design-system';
import FileTree, { FileTreeEntry } from './FileTree';
import PackageRepairCard from './PackageRepairCard';
import PackageEscalationsCard from './PackageEscalationsCard';

const { Text, Title } = Typography;

// Tell Monaco to load workers from CDN — the default Vite setup doesn't
// bundle them, and this avoids having to configure Vite's worker plugin.
try {
  loader.config({
    paths: { vs: 'https://cdn.jsdelivr.net/npm/monaco-editor@0.52.0/min/vs' },
  });
} catch {
  // ignore — loader.config can only be called once; subsequent calls throw
}

// ── Helpers ──────────────────────────────────────────────────────────

// Phases we *know* /packages/build runs through server-side. We don't get
// progress events from the backend (the endpoint is synchronous), so we
// drive a time-based animation through these phase labels. Duration is
// tuned to a typical 6-10s build: we reach ~90% after 10s, then park
// until the real response lands. That way the bar never looks frozen but
// also never claims "done" before the server agrees.
const BUILD_PHASES = [
  { key: 'skills', label: 'Resolving skills' },
  { key: 'mcps', label: 'Resolving MCP servers' },
  { key: 'resources', label: 'Fetching KBs + data sources' },
  { key: 'policies', label: 'Compiling Cedar policies' },
  { key: 'guardrails', label: 'Binding guardrails' },
  { key: 'sources', label: 'Generating agent source files' },
  { key: 'configs', label: 'Writing runtime + gateway + memory configs' },
  { key: 'docs', label: 'Rendering README + architecture docs' },
  { key: 'manifest', label: 'Computing manifest checksums' },
  { key: 's3', label: 'Uploading to S3' },
];

interface FileDraft {
  original: string;
  current: string;
  reviewed: boolean;
}

// Animated progress panel shown while the /packages/build request is
// in flight. Props keep it testable in isolation.
function PackageBuildProgress({
  startedAt,
  error,
  onBack,
  onRetry,
}: {
  startedAt: number;
  error?: string | null;
  onBack?: () => void;
  onRetry?: () => void;
}) {
  const [now, setNow] = useState<number>(Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 200);
    return () => clearInterval(id);
  }, []);

  const elapsedMs = Math.max(0, now - startedAt);
  // Asymptotic curve: 0 → 90% over ~10s, then crawl toward 95%. The real
  // "100%" only lands when the mutation resolves and this component
  // unmounts, so we never hit 100% via the timer.
  const targetPct = Math.min(95, 90 * (1 - Math.exp(-elapsedMs / 3500)));
  const phaseIdx = Math.min(
    BUILD_PHASES.length - 1,
    Math.floor((targetPct / 95) * BUILD_PHASES.length),
  );

  return (
    <div style={{ maxWidth: 640, margin: '0 auto', padding: '48px 24px' }}>
      <Title level={4} style={{ marginBottom: 4 }}>Building package…</Title>
      <Text type="secondary">
        Your confirmed proposal is being packaged. This usually takes 5–15 seconds.
      </Text>

      <div style={{ marginTop: 24 }}>
        <Progress
          percent={Math.round(targetPct)}
          status={error ? 'exception' : 'active'}
          showInfo
          strokeColor={error ? undefined : { from: '#108ee9', to: '#87d068' }}
        />
      </div>

      <div style={{ marginTop: 32 }}>
        <Steps
          direction="vertical"
          size="small"
          current={phaseIdx}
          status={error ? 'error' : 'process'}
          items={BUILD_PHASES.map((p, i) => ({
            title: p.label,
            description: i === phaseIdx && !error
              ? <Text type="secondary" style={{ fontSize: 12 }}>in progress…</Text>
              : undefined,
          }))}
        />
      </div>

      {error && (
        <>
          <Alert
            style={{ marginTop: 16 }}
            type="error"
            showIcon
            message="Package build failed"
            description={error}
          />
          <div style={{ marginTop: 16, display: 'flex', gap: 8 }}>
            {onBack && (
              <Button onClick={onBack}>Back to proposal</Button>
            )}
            {onRetry && (
              <Button type="primary" onClick={onRetry}>Retry build</Button>
            )}
          </div>
        </>
      )}

      <div style={{ marginTop: 16, textAlign: 'right' }}>
        <Text type="secondary" style={{ fontSize: 11 }}>
          elapsed {(elapsedMs / 1000).toFixed(1)}s
        </Text>
      </div>
    </div>
  );
}

function emptyValidationState(): ValidationError[] {
  return [];
}


// Build-error normalizer. Tolerates the three shapes FastAPI can send:
//   1. string — simple HTTPException(detail="...")
//   2. object with ``message`` — the 422 structured payload
//   3. axios network error with no response body
// Anything else falls back to ``err.message``. Never returns an
// object, so Ant Design's message.error and the error Alert can
// render it safely.
export function _readableBuildError(err: unknown): string {
  if (!axios.isAxiosError(err)) return 'Could not build package';
  const data = err.response?.data as
    | { detail?: unknown }
    | undefined;
  const detail = data?.detail;
  if (typeof detail === 'string') return detail;
  if (detail && typeof detail === 'object') {
    const d = detail as {
      message?: unknown;
      errors?: unknown[];
      validation_errors?: unknown[];
    };
    if (typeof d.message === 'string') return d.message;
    const counts: string[] = [];
    if (Array.isArray(d.errors) && d.errors.length > 0) {
      counts.push(`${d.errors.length} skill authorization`);
    }
    if (Array.isArray(d.validation_errors) && d.validation_errors.length > 0) {
      counts.push(`${d.validation_errors.length} validation`);
    }
    if (counts.length > 0) {
      return `Package build failed: ${counts.join(' + ')} error(s)`;
    }
  }
  return err.message || 'Could not build package';
}

function binarySize(_file: PackageManifestFile): string {
  // We don't store bytes in manifest — show a generic label.
  return 'Binary artifact';
}

// ── Page ─────────────────────────────────────────────────────────────

type PageParams = {
  wid?: string;
  pid?: string;
  pkgId?: string;
};

export default function PackageReviewPage() {
  const params = useParams<PageParams>();
  const navigate = useNavigate();

  const { wid: workspaceId, pid: proposalId, pkgId: pkgIdFromRoute } = params;

  // If we land via proposal route, we need to resolve or build the package.
  const [resolvedPkgId, setResolvedPkgId] = useState<string | null>(
    pkgIdFromRoute || null,
  );

  const buildPackage = useBuildPackage(workspaceId);
  // Stable mutateAsync reference so the resolve effect can depend on it
  // without re-running on every render (avoids the react-hooks/exhaustive-deps
  // suppression that hid stale-closure risks previously).
  const buildMutateAsync = buildPackage.mutateAsync;

  // Build progress state. We don't derive startedAt from buildPackage.isPending
  // alone because the mutation starts pending on the initial `list packages`
  // round-trip — we want the timer to start when the build itself begins.
  const [buildStartedAt, setBuildStartedAt] = useState<number | null>(null);
  const [buildError, setBuildError] = useState<string | null>(null);

  // Resolve pkg_id from proposal if missing.
  useEffect(() => {
    let cancelled = false;
    async function resolve() {
      if (resolvedPkgId || !proposalId || !workspaceId) return;
      try {
        // One proposal ↔ one package (backend migration 024). The list
        // endpoint returns at most one matching row; no tie-breaker
        // logic needed. If nothing comes back, kick off an initial
        // build — the backend upserts so subsequent calls are
        // idempotent against the same row.
        const resp = await apiClient.get<Array<{ pkg_id: string; proposal_id: string }>>(
          '/api/v1/packages',
          { params: { workspace_id: workspaceId } },
        );
        const existing = resp.data.find((p) => p.proposal_id === proposalId);
        if (existing) {
          if (!cancelled) setResolvedPkgId(existing.pkg_id);
          return;
        }
        if (!cancelled) setBuildStartedAt(Date.now());
        const built = await buildMutateAsync(proposalId);
        if (!cancelled) setResolvedPkgId(built.pkg_id);
      } catch (err: unknown) {
        // The build endpoint returns ``detail`` as either a plain
        // string (404/500/etc.) or an object on 422:
        //   { message, errors: [...], validation_errors: [...] }
        // Rendering that object directly crashes React. Normalize to
        // a human-readable string so the error card + toast survive.
        const detail = _readableBuildError(err);
        if (!cancelled) setBuildError(detail);
        message.error(detail);
      }
    }
    resolve();
    return () => { cancelled = true; };
  }, [proposalId, workspaceId, resolvedPkgId, buildMutateAsync]);

  const { data: pkg, isLoading, refetch: refetchPkg } = usePackage(resolvedPkgId ?? undefined);
  const update = useUpdatePackageFile();
  const sign = useSignPackage(workspaceId);
  const validate = useValidatePackage();
  // Eval gate — canonically lives next to Sign Off. Running evaluation
  // is optional; a passed result unlocks signing only when the backend
  // returns non-null. Previously the gate was on a bypass button on
  // WorkspaceDetailPage, so the canonical flow never saw it.
  const runEval = useRunEvaluation();
  const [evalResult, setEvalResult] = useState<EvalResult | null>(null);
  const [evalRunning, setEvalRunning] = useState(false);

  // Phase 5.4 sandbox verification gate. Sign Off requires a passing
  // run against the current content hash — editing a file
  // invalidates the prior run the same way it invalidates the sig.
  const verify = useVerifyPackage();
  const { data: latestVerification } = useLatestVerification(resolvedPkgId ?? undefined);

  // Drafts keyed by file path
  const [drafts, setDrafts] = useState<Record<string, FileDraft>>({});
  const [activePath, setActivePath] = useState<string | null>(null);
  const [validationErrors, setValidationErrors] = useState<ValidationError[]>(emptyValidationState());
  const [lastScanAt, setLastScanAt] = useState<string | null>(null);
  const [infoOpen, setInfoOpen] = useState(true);
  const [diffOpen, setDiffOpen] = useState(true);
  const activeFile = usePackageFile(resolvedPkgId ?? undefined, activePath ?? undefined);
  const loadedPathRef = useRef<string | null>(null);

  // Auto-select the first non-binary file once the package is loaded.
  useEffect(() => {
    if (!pkg || activePath) return;
    const first = pkg.manifest.files.find((f) => !isBinaryPath(f.path));
    if (first) setActivePath(first.path);
  }, [pkg, activePath]);

  // Seed draft when file content arrives (only the first time for a path).
  // `drafts` intentionally omitted from deps — setDrafts's functional form
  // reads the latest value, and including it here would re-run the effect
  // on every file edit (not just when the active file changes).
  useEffect(() => {
    if (!activePath || activeFile.data == null) return;
    setDrafts((prev) => {
      if (prev[activePath]) return prev;
      loadedPathRef.current = activePath;
      return {
        ...prev,
        [activePath]: {
          original: activeFile.data as string,
          current: activeFile.data as string,
          reviewed: true,
        },
      };
    });
  }, [activePath, activeFile.data]);

  // Status flags — the backend now enforces one proposal ↔ one
  // package with these exact transitions:
  //   build_failed → built → signed → deployed
  //              ↑________↑  (edit a signed file auto-reverts to built)
  // ``deployed`` is terminal — no more edits, no more signs. To ship a
  // new change the user has to create a new proposal.
  const isSigned = pkg?.status === 'signed';
  const isDeployed = pkg?.status === 'deployed';
  // Edits allowed on everything EXCEPT deployed; editing a signed
  // package auto-unfreezes it server-side (see PUT /files).
  const readOnly = isDeployed;

  // Separate "reviewed" signal from draft store — otherwise
  // ``markAllReviewed`` ends up fabricating empty drafts for unopened
  // files, which in turn tricks the client-side JSON scanner into
  // "Invalid JSON: Unexpected end of input" errors on every config.
  // Declared here (before treeEntries) to avoid TDZ.
  const [markedReviewed, setMarkedReviewed] = useState<Set<string>>(new Set());

  const treeEntries = useMemo<FileTreeEntry[]>(() => {
    if (!pkg) return [];
    return pkg.manifest.files.map((f) => {
      const draft = drafts[f.path];
      const pathErrors = validationErrors.filter((e) => e.path === f.path);
      return {
        path: f.path,
        modified: !!draft && draft.current !== draft.original,
        hasError: pathErrors.some((e) => e.severity === 'error'),
        hasWarning: pathErrors.some((e) => e.severity === 'warning'),
        reviewed: !!draft?.reviewed || markedReviewed.has(f.path),
      };
    });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pkg, drafts, validationErrors, markedReviewed]);

  const dirtyPaths = useMemo(
    () => Object.keys(drafts).filter((p) => drafts[p].current !== drafts[p].original),
    [drafts],
  );
  const anyDirty = dirtyPaths.length > 0;
  const isReviewed = (path: string): boolean =>
    !!drafts[path]?.reviewed || markedReviewed.has(path);
  const reviewStats = useMemo(() => {
    if (!pkg) return { reviewed: 0, total: 0, done: false };
    const nonBinary = pkg.manifest.files.filter((f) => !isBinaryPath(f.path));
    const reviewed = nonBinary.filter((f) => isReviewed(f.path)).length;
    return {
      reviewed,
      total: nonBinary.length,
      done: reviewed === nonBinary.length,
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pkg, drafts, markedReviewed]);
  const allFetched = reviewStats.done;

  // Opt-in shortcut: mark every non-binary file as reviewed without
  // opening each one. Useful when the package is generated by a trusted
  // pipeline (repair agent, signed build) and the human only needs to
  // spot-check a subset. We still want the *gate* to exist so users
  // know unreviewed files exist — we just make the override explicit.
  const markAllReviewed = () => {
    if (!pkg) return;
    setMarkedReviewed((prev) => {
      const next = new Set(prev);
      for (const f of pkg.manifest.files) {
        if (!isBinaryPath(f.path)) next.add(f.path);
      }
      return next;
    });
  };

  const hasValidationErrors = validationErrors.some((e) => e.severity === 'error');

  // Save the current file
  const handleSave = async () => {
    if (!activePath || !resolvedPkgId) return;
    const draft = drafts[activePath];
    if (!draft || draft.current === draft.original) {
      message.info('No changes to save.');
      return;
    }
    try {
      await update.mutateAsync({
        pkgId: resolvedPkgId, path: activePath, content: draft.current,
      });
      setDrafts((prev) => ({
        ...prev,
        [activePath]: { ...prev[activePath], original: prev[activePath].current },
      }));
      message.success('Saved.');
      refetchPkg();
    } catch (err: unknown) {
      const detail = axios.isAxiosError(err)
        ? ((err.response?.data as { detail?: string } | undefined)?.detail ?? err.message)
        : 'Save failed';
      message.error(detail);
    }
  };

  // Run server-side validation.
  const handleScan = async () => {
    if (!resolvedPkgId) return;
    // Client-side: JSON parse check and empty-policy warn. Keeps feedback
    // immediate even if server is slow. Only scans files the user has
    // edited (drafts with current != original) — otherwise the
    // authoritative check is the server-side /validate endpoint which
    // reads directly from S3 and doesn't depend on browser state.
    const clientErrs: ValidationError[] = [];
    for (const path of Object.keys(drafts)) {
      const d = drafts[path];
      // Skip files the user hasn't actually modified. Their original
      // content came from S3 and was already validated at build time;
      // re-checking an empty-because-never-fetched draft produces
      // spurious "Invalid JSON" errors.
      if (d.current === d.original) continue;
      if (path.endsWith('.json')) {
        try {
          JSON.parse(d.current);
        } catch (e: unknown) {
          const msg = e instanceof Error ? e.message : 'parse error';
          clientErrs.push({
            path, severity: 'error', message: `Invalid JSON: ${msg}`,
          });
        }
      }
      if (path === 'configs/policy.cedar' && !d.current.trim()) {
        clientErrs.push({
          path, severity: 'warning', message: 'Cedar policy is empty.',
        });
      }
    }

    try {
      const result = await validate.mutateAsync(resolvedPkgId);
      const merged: ValidationError[] = [...clientErrs];
      for (const e of result.errors) {
        if (!merged.find((m) => m.path === e.path && m.message === e.message)) {
          merged.push(e);
        }
      }
      setValidationErrors(merged);
      setLastScanAt(new Date().toISOString());
      if (merged.some((e) => e.severity === 'error')) {
        message.warning(`${merged.length} issue(s) found.`);
      } else {
        message.success('Validation passed.');
      }
    } catch (err: any) {
      // Server validate not available — fall back to client-only.
      setValidationErrors(clientErrs);
      setLastScanAt(new Date().toISOString());
      if (clientErrs.length === 0) message.success('Client-side checks passed.');
      else message.warning(`${clientErrs.length} client-side issue(s).`);
    }
  };

  // Sign off / deploy
  const handleSignOff = async () => {
    if (!resolvedPkgId) return;
    if (anyDirty) {
      message.warning('Save pending changes before signing.');
      return;
    }
    try {
      await sign.mutateAsync(resolvedPkgId);
      message.success('Package signed. Ready to deploy.');
      refetchPkg();
    } catch (err: any) {
      message.error(err?.response?.data?.detail || 'Sign failed');
    }
  };

  const [deploying, setDeploying] = useState(false);
  const handleDeploy = async () => {
    if (!pkg || deploying) return;
    setDeploying(true);
    try {
      // Canonical endpoint is POST /deployments/build — it takes
      // proposal_id + workspace_id and the orchestrator looks up the
      // latest signed package for the proposal. There's no
      // package_id-scoped deploy (yet); the old code sent the wrong
      // path and got 405 Method Not Allowed with no useful toast.
      const resp = await apiClient.post<{ id: string }>(
        '/api/v1/deployments/build',
        {
          proposal_id: pkg.proposal_id,
          workspace_id: pkg.workspace_id,
        },
      );
      message.success('Deploy started.');
      navigate(`/deployments/${resp.data.id}`);
    } catch (err: any) {
      message.error(err?.response?.data?.detail || 'Deploy failed');
    } finally {
      setDeploying(false);
    }
  };

  // ── Render ──

  // Always-available "back to proposal" navigation — users should
  // never get trapped on the package page. The bare
  // /workspaces/:wid/proposals/:pid URL doesn't match any route in
  // routes.tsx (only /edit and /package do), so route to the editor
  // directly — that's where the proposal actually lives as a page.
  const backToProposal = () => {
    if (workspaceId && proposalId) {
      navigate(`/workspaces/${workspaceId}/proposals/${proposalId}/edit`);
    } else if (workspaceId) {
      // No proposalId — fall back to the workspace detail page's
      // Proposal tab (default tab is chat, but the page renders a
      // proposal placeholder when there's a session proposal).
      navigate(`/workspaces/${workspaceId}`);
    } else {
      navigate(-1);
    }
  };

  const retryBuild = () => {
    if (!proposalId) return;
    setBuildError(null);
    setBuildStartedAt(Date.now());
    buildMutateAsync(proposalId)
      .then((built) => setResolvedPkgId(built.pkg_id))
      .catch((err: unknown) => {
        const detail = _readableBuildError(err);
        setBuildError(detail);
      });
  };

  if (!resolvedPkgId || isLoading || !pkg) {
    // Real-looking progress panel while the synchronous /packages/build
    // is in flight OR the error state lingers after a failed build.
    // Falls back to a plain spinner for the brief window between page
    // mount and the list-packages round-trip that precedes the build.
    if (buildStartedAt || buildError) {
      return (
        <PackageBuildProgress
          startedAt={buildStartedAt ?? Date.now()}
          error={buildError}
          onBack={backToProposal}
          onRetry={buildError ? retryBuild : undefined}
        />
      );
    }
    return (
      <div style={{ display: 'flex', justifyContent: 'center', padding: 64 }}>
        <Spin size="large" tip="Loading…" />
      </div>
    );
  }

  const activeDraft = activePath ? drafts[activePath] : undefined;
  const activeManifestFile = activePath
    ? pkg.manifest.files.find((f) => f.path === activePath)
    : undefined;
  const activeIsBinary = activePath ? isBinaryPath(activePath) : false;
  const activePathErrors = validationErrors.filter((e) => e.path === activePath);

  // A build_failed package carries unresolved manifest findings — the
  // backend's /sign endpoint will return 409 until the repair flow
  // clears them. Gate the button locally so the user isn't confused by
  // a distant server error.
  const buildFailed = pkg.status === 'build_failed';
  const evalFailed = evalResult !== null && !evalResult.passed;
  // Verification gate: must have a passing run against the CURRENT
  // content hash. ``stale`` covers the "verified earlier but edited
  // since" case.
  const verificationOk =
    !!latestVerification
    && latestVerification.exists === true
    && latestVerification.passed === true
    && latestVerification.stale === false;
  const verificationFailed =
    !!latestVerification
    && latestVerification.exists === true
    && latestVerification.passed === false
    && latestVerification.stale === false;

  const signDisabled = readOnly
    || anyDirty
    || !allFetched
    || hasValidationErrors
    || buildFailed
    || evalFailed
    || !verificationOk
    || sign.isPending;

  const signDisabledReason = (() => {
    if (readOnly) return 'Already signed';
    if (buildFailed) return 'Resolve build findings (ask expert to fix)';
    if (anyDirty) return 'Save pending changes';
    if (!allFetched) return 'Review every file before signing';
    if (hasValidationErrors) return 'Resolve validation errors';
    if (evalFailed) return 'Re-run evaluation until it passes';
    if (verificationFailed) return 'Fix verification failures, then re-run Verify';
    if (!verificationOk) return 'Run Verify (sandbox execution) first';
    return null;
  })();

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: 'calc(100vh - 64px)' }}>
      <PageHeader
        title={`Package ${pkg.pkg_id.slice(0, 8)}`}
        subtitle={
          <Space size={8} wrap>
            <StatusBadge status={pkg.status} />
            {pkg.content_hash && (
              <Text code style={{ fontSize: 12 }} title="content hash">
                <LockOutlined style={{ marginRight: 4 }} />
                {pkg.content_hash.slice(0, 16)}…
              </Text>
            )}
            <Text type="secondary" style={{ fontSize: 12 }}>
              Workspace:{' '}
              <Link to={`/workspaces/${pkg.workspace_id}`}>
                {pkg.workspace_id.slice(0, 8)}
              </Link>
            </Text>
            <Text type="secondary" style={{ fontSize: 12 }}>
              Proposal: {pkg.proposal_id.slice(0, 8)}
            </Text>
          </Space>
        }
        breadcrumbs={[
          { title: 'Workspaces', href: '/workspaces' },
          ...(workspaceId
            ? [{
                title: 'Workspace',
                href: `/workspaces/${workspaceId}`,
              }]
            : []),
          ...(workspaceId && proposalId
            ? [{
                title: 'Proposal',
                href: `/workspaces/${workspaceId}/proposals/${proposalId}/edit`,
              }]
            : []),
          { title: 'Package Review' },
        ]}
        extra={
          <Space>
            <Button
              icon={<SaveOutlined />}
              onClick={handleSave}
              disabled={readOnly || !activePath || !activeDraft
                || activeDraft.current === activeDraft.original
                || update.isPending}
              loading={update.isPending}
            >
              Save
            </Button>
            <Button
              icon={<FileSearchOutlined />}
              onClick={handleScan}
              loading={validate.isPending}
              disabled={readOnly}
            >
              Scan
            </Button>
            <Button
              icon={<SafetyCertificateOutlined />}
              loading={evalRunning}
              disabled={readOnly || buildFailed}
              onClick={async () => {
                if (!workspaceId || !proposalId) return;
                setEvalRunning(true);
                try {
                  const result = await runEval.mutateAsync({
                    workspace_id: workspaceId,
                    proposal_id: proposalId,
                  });
                  setEvalResult(result);
                  if (result.passed) {
                    message.success('Evaluation passed — safe to sign');
                  } else {
                    message.warning(
                      'Evaluation found issues — see summary below',
                    );
                  }
                } catch (err: any) {
                  message.error(err?.response?.data?.detail || 'Evaluation failed');
                } finally {
                  setEvalRunning(false);
                }
              }}
            >
              Run Eval
            </Button>
            <Button
              icon={<ThunderboltOutlined />}
              loading={verify.isPending}
              disabled={readOnly || buildFailed}
              onClick={async () => {
                if (!resolvedPkgId) return;
                try {
                  const result = await verify.mutateAsync(resolvedPkgId);
                  if (result.passed) {
                    message.success('Verification passed — all probes green');
                  } else {
                    const failed = (result.probes || []).filter((p) => !p.passed);
                    message.warning(
                      `Verification failed — ${failed.length} probe(s) errored. See card below.`,
                    );
                  }
                } catch (err: any) {
                  message.error(err?.response?.data?.detail || 'Verify failed');
                }
              }}
            >
              Verify
            </Button>
            {/* Rebuild escape hatch: if the admin enabled new skills
                or the user edited the proposal mid-review, a fresh
                build picks up the changes. Server upserts the same
                pkg_id (migration 024) so the review URL stays valid.
                Disabled on deployed (terminal). */}
            {!isDeployed && (
              <Popconfirm
                title="Rebuild the package?"
                description="Re-runs the build from the latest proposal. A signed package will revert to 'built' and require another sign."
                onConfirm={async () => {
                  if (!proposalId) return;
                  try {
                    await buildMutateAsync(proposalId);
                    await refetchPkg();
                    message.success('Rebuilt from latest proposal.');
                  } catch (err: unknown) {
                    message.error(_readableBuildError(err));
                  }
                }}
                okText="Rebuild"
              >
                <Button
                  icon={<ThunderboltOutlined />}
                  loading={buildPackage.isPending}
                >
                  Rebuild
                </Button>
              </Popconfirm>
            )}
            <Button
              type="default"
              icon={<InfoCircleOutlined />}
              onClick={() => setInfoOpen((v) => !v)}
            >
              Info
            </Button>
            {!isSigned && reviewStats.total > 0 && (
              <Tag
                color={reviewStats.done ? 'success' : 'default'}
                style={{ fontSize: 12, margin: 0 }}
              >
                Reviewed {reviewStats.reviewed}/{reviewStats.total}
              </Tag>
            )}
            {!isSigned && !reviewStats.done && reviewStats.total > 0 && (
              <Popconfirm
                title="Mark every file as reviewed?"
                description="Use when you've spot-checked the package and trust the generator. You can still open any file after."
                onConfirm={markAllReviewed}
                okText="Mark all reviewed"
              >
                <Button size="small" type="link" style={{ padding: 0 }}>
                  Mark all reviewed
                </Button>
              </Popconfirm>
            )}
            {isDeployed ? (
              <Button
                type="primary"
                icon={<RocketOutlined />}
                onClick={() => pkg.deployment_id && navigate(`/deployments/${pkg.deployment_id}`)}
                disabled={!pkg.deployment_id}
              >
                View deployment
              </Button>
            ) : isSigned ? (
              <Button
                type="primary"
                icon={<RocketOutlined />}
                onClick={handleDeploy}
                loading={deploying}
                disabled={deploying}
              >
                Deploy
              </Button>
            ) : (
              <Popconfirm
                title="Freeze this package?"
                description="After signing, the content hash is recorded. Editing a file re-opens the package for another sign."
                onConfirm={handleSignOff}
                okText="Sign"
                disabled={signDisabled}
              >
                <Tooltip
                  title={signDisabledReason ?? undefined}
                  placement="bottomLeft"
                >
                  <Button
                    type="primary"
                    icon={<SafetyCertificateOutlined />}
                    disabled={signDisabled}
                    loading={sign.isPending}
                  >
                    Sign Off
                  </Button>
                </Tooltip>
              </Popconfirm>
            )}
          </Space>
        }
      />

      {isSigned && (
        <Alert
          type="info"
          showIcon
          icon={<SafetyCertificateOutlined />}
          style={{ margin: '0 16px 8px' }}
          message={
            <Space>
              <Text strong>Signed — ready to deploy</Text>
              <Text code>{pkg.content_hash?.slice(0, 16)}…</Text>
              {pkg.signed_at && (
                <Text type="secondary">
                  signed {new Date(pkg.signed_at).toLocaleString()}
                </Text>
              )}
              <Text type="secondary" style={{ fontSize: 12 }}>
                (editing a file re-opens the package for another sign)
              </Text>
            </Space>
          }
        />
      )}

      {isDeployed && (
        <Alert
          type="success"
          showIcon
          icon={<LockOutlined />}
          style={{ margin: '0 16px 8px' }}
          message={
            <Space>
              <Text strong>Deployed — immutable</Text>
              {pkg.deployment_id && (
                <Text code>deployment {pkg.deployment_id.slice(0, 8)}</Text>
              )}
              <Text type="secondary" style={{ fontSize: 12 }}>
                To ship another change, create a new proposal revision.
              </Text>
            </Space>
          }
        />
      )}

      {/* Phase 5.2b: surface build findings + expert-agent repair entry.
          Also fed failing sandbox probes so verify failures get the same
          "Ask expert to fix" CTA even when the manifest is clean. */}
      {!isSigned && !isDeployed && (
        <PackageRepairCard
          pkgId={pkg.pkg_id}
          manifest={pkg.manifest}
          onFinished={() => refetchPkg()}
          verificationFailures={
            latestVerification?.exists && latestVerification.passed === false
              ? (latestVerification.probes ?? [])
                  .filter((p) => !p.passed)
                  .map((p) => ({
                    name: p.name,
                    exit_code: p.exit_code,
                    stderr: p.stderr,
                    stdout: p.stdout,
                  }))
              : undefined
          }
        />
      )}

      {/* Phase 5.1c: dept-admin escalations on this package. Renders
          nothing on a clean package; when the repair agent handed off
          (or the user clicked "Escalate"), shows the status banner +
          resolution note once admin acts. */}
      <PackageEscalationsCard
        pkgId={pkg.pkg_id}
        proposalId={pkg.proposal_id}
        workspaceId={pkg.workspace_id}
      />

      {/* Verification status (Phase 5.4). Always shown when any run
          exists so the user knows the current state at a glance —
          fresh pass / stale / failed / never-run each get their own
          colored banner. Sign Off is gated on a fresh passing run.

          Failing runs render the probe logs expanded by default and
          expose two recovery CTAs — "Re-verify" (re-run sandbox after
          manual edits) and "Ask expert to fix" (enqueue the repair
          agent). Without those, the user sees the failure but has no
          visible next step. */}
      {latestVerification?.exists && (
        <Alert
          style={{ margin: '0 16px 8px' }}
          showIcon
          type={
            latestVerification.stale
              ? 'warning'
              : latestVerification.passed
                ? 'success'
                : 'error'
          }
          message={
            <Space wrap>
              <Text strong>
                {latestVerification.stale
                  ? 'Verification is stale — content changed since last run'
                  : latestVerification.passed
                    ? 'Verification passed — safe to sign'
                    : 'Verification failed — fix probes before signing'}
              </Text>
              {(latestVerification.probes ?? []).map((p) => (
                <Tag
                  key={p.name}
                  color={p.passed ? 'success' : 'error'}
                  style={{ fontFamily: 'monospace', fontSize: 11 }}
                >
                  {p.passed ? '✓' : '✗'} {p.name}
                </Tag>
              ))}
              {latestVerification.duration_ms != null && (
                <Text type="secondary" style={{ fontSize: 11 }}>
                  {(latestVerification.duration_ms / 1000).toFixed(1)}s
                </Text>
              )}
            </Space>
          }
          description={
            (() => {
              const failed = (latestVerification.probes ?? []).filter(
                (p) => !p.passed,
              );
              const hasFailure =
                failed.length > 0 || !!latestVerification.error;
              if (!hasFailure) return null;
              // Try to parse a failing file path out of the first probe's
              // stderr (pyflakes/import traceback) so the user can jump
              // straight to the offending file. Best-effort only.
              const firstErrText =
                failed[0]?.stderr || failed[0]?.stdout || '';
              const pathMatch = firstErrText.match(
                /File "(?:\.\/)?(?:pkg\/)?([^"]+\.py)"|([A-Za-z_][A-Za-z0-9_/]*\.py):\d+/,
              );
              const jumpPath = pathMatch?.[1] || pathMatch?.[2];
              return (
                <Collapse
                  ghost
                  size="small"
                  style={{ marginTop: 4 }}
                  defaultActiveKey={['detail']}
                  items={[{
                    key: 'detail',
                    label: (
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        Probe logs ({failed.length} failing) + recovery
                      </Text>
                    ),
                    children: (
                      <div>
                        {latestVerification.error && (
                          <Text type="danger" style={{ fontSize: 12 }}>
                            {latestVerification.error}
                          </Text>
                        )}
                        {failed.map((p) => (
                          <div
                            key={p.name}
                            style={{
                              marginTop: 8,
                              padding: 8,
                              background: 'var(--ant-color-fill-tertiary)',
                              borderRadius: 4,
                            }}
                          >
                            <Text strong style={{ fontSize: 12 }}>
                              {p.name} · exit {p.exit_code}
                            </Text>
                            <pre style={{
                              margin: '4px 0 0',
                              fontSize: 11,
                              whiteSpace: 'pre-wrap',
                              wordBreak: 'break-all',
                            }}>
                              {p.stderr || p.stdout || '(no output)'}
                            </pre>
                          </div>
                        ))}
                        <Space wrap style={{ marginTop: 12 }}>
                          <Button
                            type="primary"
                            icon={<ThunderboltOutlined />}
                            loading={verify.isPending}
                            disabled={readOnly || buildFailed}
                            onClick={async () => {
                              if (!resolvedPkgId) return;
                              try {
                                const result = await verify.mutateAsync(
                                  resolvedPkgId,
                                );
                                if (result.passed) {
                                  message.success(
                                    'Verification passed — safe to sign',
                                  );
                                } else {
                                  const f = (result.probes || []).filter(
                                    (x) => !x.passed,
                                  );
                                  message.warning(
                                    `Still failing — ${f.length} probe(s) errored.`,
                                  );
                                }
                              } catch (err: any) {
                                message.error(
                                  err?.response?.data?.detail ||
                                  'Re-verify failed',
                                );
                              }
                            }}
                          >
                            Re-verify
                          </Button>
                          {jumpPath && (
                            <Button
                              icon={<FileSearchOutlined />}
                              onClick={() => {
                                const candidate =
                                  pkg?.manifest.files.find(
                                    (f) => f.path === jumpPath,
                                  )
                                    ? jumpPath
                                    : pkg?.manifest.files.find(
                                        (f) => f.path.endsWith(jumpPath),
                                      )?.path;
                                if (candidate) {
                                  setActivePath(candidate);
                                  message.info(`Opened ${candidate}`);
                                } else {
                                  message.warning(
                                    `${jumpPath} not found in manifest`,
                                  );
                                }
                              }}
                            >
                              Open {jumpPath}
                            </Button>
                          )}
                          <Text type="secondary" style={{ fontSize: 11 }}>
                            Or use "Ask expert to fix" below — the repair
                            agent sees the same probe logs.
                          </Text>
                        </Space>
                      </div>
                    ),
                  }]}
                />
              );
            })()
          }
        />
      )}

      {/* Eval result summary — canonical location now that Run Eval
          lives here. Sign Off is gated on passed==true when this is
          non-null. */}
      {evalResult && (
        <Alert
          style={{ margin: '8px 16px' }}
          showIcon
          type={evalResult.passed ? 'success' : 'warning'}
          message={
            <Space>
              <Text strong>
                {evalResult.passed
                  ? 'Evaluation passed'
                  : 'Evaluation failed — fix issues before signing'}
              </Text>
              {evalResult.summary?.results?.map((r: any) => (
                <Tag
                  key={r.metric}
                  color={r.passed ? 'success' : 'error'}
                >
                  {r.metric.replace(/_/g, ' ')}:{' '}
                  {(r.value * 100).toFixed(0)}%
                </Tag>
              ))}
            </Space>
          }
          description={
            !evalResult.passed && evalResult.summary?.config_issues?.length ? (
              <ul style={{ margin: '4px 0 0 16px', padding: 0, fontSize: 12 }}>
                {evalResult.summary.config_issues.slice(0, 5).map(
                  (issue: string, i: number) => (
                    <li key={i}>{issue.slice(0, 180)}</li>
                  ),
                )}
              </ul>
            ) : undefined
          }
        />
      )}

      <div
        style={{
          flex: 1, minHeight: 0,
          display: 'grid',
          gridTemplateColumns: `220px 1fr ${infoOpen ? '280px' : '0px'}`,
          gap: 0,
          borderTop: '1px solid var(--ant-color-border)',
        }}
      >
        {/* Left: file tree */}
        <aside
          style={{
            borderRight: '1px solid var(--ant-color-border)',
            overflowY: 'auto',
            background: 'var(--ant-color-fill-quaternary)',
          }}
        >
          <div style={{ padding: '8px 10px', borderBottom: '1px solid var(--ant-color-border)' }}>
            <Space size={4}>
              <FolderOpenOutlined />
              <Text strong style={{ fontSize: 12 }}>Files ({pkg.manifest.files.length})</Text>
            </Space>
          </div>
          <FileTree
            entries={treeEntries}
            activePath={activePath}
            onSelect={setActivePath}
          />
        </aside>

        {/* Center: editor + bottom validation/diff */}
        <section
          style={{
            display: 'grid',
            gridTemplateRows: diffOpen && (activePathErrors.length > 0 || activeDraft?.current !== activeDraft?.original)
              ? '1fr 220px'
              : '1fr 28px',
            minHeight: 0,
          }}
        >
          <div style={{ overflow: 'hidden', position: 'relative' }}>
            {!activePath ? (
              <Empty description="Select a file to review" style={{ marginTop: 80 }} />
            ) : activeIsBinary ? (
              <Empty
                description={
                  <>
                    <div>{binarySize(activeManifestFile!)}</div>
                    <Text type="secondary">{activePath}</Text>
                  </>
                }
                style={{ marginTop: 80 }}
              />
            ) : activeFile.isLoading && !activeDraft ? (
              <div style={{ padding: 40, textAlign: 'center' }}><Spin /></div>
            ) : (
              <Editor
                height="100%"
                language={languageForPath(activePath)}
                value={activeDraft?.current ?? ''}
                onChange={(value) => {
                  if (!activePath) return;
                  setDrafts((prev) => ({
                    ...prev,
                    [activePath]: {
                      original: prev[activePath]?.original ?? value ?? '',
                      current: value ?? '',
                      reviewed: true,
                    },
                  }));
                }}
                options={{
                  readOnly,
                  minimap: { enabled: false },
                  fontSize: 13,
                  wordWrap: 'on',
                  automaticLayout: true,
                  scrollBeyondLastLine: false,
                }}
              />
            )}
          </div>

          {/* Bottom panel: validation + diff */}
          <div
            style={{
              borderTop: '1px solid var(--ant-color-border)',
              background: 'var(--ant-color-bg-container)',
              overflow: 'auto',
              fontSize: 12,
            }}
          >
            <div
              style={{
                display: 'flex', alignItems: 'center',
                justifyContent: 'space-between',
                padding: '4px 12px',
                borderBottom: diffOpen ? '1px solid var(--ant-color-border)' : 'none',
                cursor: 'pointer',
              }}
              onClick={() => setDiffOpen((v) => !v)}
            >
              <Space size={8}>
                <ThunderboltOutlined />
                <Text strong style={{ fontSize: 12 }}>Validation</Text>
                {validationErrors.length === 0 && lastScanAt && (
                  <Tag color="success" style={{ fontSize: 11 }}>Clean</Tag>
                )}
                {validationErrors.some((e) => e.severity === 'error') && (
                  <Tag color="error" style={{ fontSize: 11 }}>
                    {validationErrors.filter((e) => e.severity === 'error').length} error(s)
                  </Tag>
                )}
                {validationErrors.some((e) => e.severity === 'warning') && (
                  <Tag color="warning" style={{ fontSize: 11 }}>
                    {validationErrors.filter((e) => e.severity === 'warning').length} warning(s)
                  </Tag>
                )}
              </Space>
              <Text type="secondary" style={{ fontSize: 11 }}>
                {diffOpen ? 'Collapse' : 'Expand'}
              </Text>
            </div>
            {diffOpen && (
              <div style={{ padding: '6px 12px' }}>
                {validationErrors.length > 0 ? (
                  <div style={{ marginBottom: 8 }}>
                    {validationErrors.map((e, i) => (
                      <div key={i} style={{ display: 'flex', gap: 8, padding: '2px 0' }}>
                        {e.severity === 'error'
                          ? <CloseCircleTwoTone twoToneColor="#ff4d4f" />
                          : <CheckCircleTwoTone twoToneColor="#faad14" />}
                        <Text code style={{ fontSize: 11 }}>{e.path}</Text>
                        {e.line != null && <Text type="secondary" style={{ fontSize: 11 }}>:{e.line}</Text>}
                        <Text style={{ fontSize: 11 }}>{e.message}</Text>
                      </div>
                    ))}
                  </div>
                ) : (
                  <Text type="secondary" style={{ fontSize: 11 }}>
                    {lastScanAt
                      ? `No issues found — last scanned ${new Date(lastScanAt).toLocaleTimeString()}`
                      : 'Run "Scan" to validate.'}
                  </Text>
                )}
                {activePath
                  && activeDraft
                  && activeDraft.current !== activeDraft.original
                  && !activeIsBinary && (
                  <div style={{ marginTop: 8 }}>
                    <Text strong style={{ fontSize: 11 }}>Diff (since build)</Text>
                    <div style={{ maxHeight: 140, overflow: 'auto', border: '1px solid var(--ant-color-border)', borderRadius: 4, marginTop: 4 }}>
                      <ReactDiffViewer
                        oldValue={activeDraft.original}
                        newValue={activeDraft.current}
                        splitView={false}
                        hideLineNumbers
                        useDarkTheme={false}
                        styles={{ contentText: { fontSize: 11 } }}
                      />
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </section>

        {/* Right: package info */}
        {infoOpen && (
          <aside
            style={{
              borderLeft: '1px solid var(--ant-color-border)',
              overflowY: 'auto',
              padding: 12,
            }}
          >
            <Title level={5} style={{ marginTop: 0 }}>Package Info</Title>
            <Descriptions column={1} size="small" bordered>
              <Descriptions.Item label="ID">
                <Text code style={{ fontSize: 11 }}>{pkg.pkg_id}</Text>
              </Descriptions.Item>
              <Descriptions.Item label="Status">
                <StatusBadge status={pkg.status} />
              </Descriptions.Item>
              <Descriptions.Item label="Built">
                {pkg.built_at ? new Date(pkg.built_at).toLocaleString() : '—'}
              </Descriptions.Item>
              {pkg.signed_at && (
                <Descriptions.Item label="Signed">
                  {new Date(pkg.signed_at).toLocaleString()}
                </Descriptions.Item>
              )}
              {pkg.content_hash && (
                <Descriptions.Item label="Hash">
                  <Text code style={{ fontSize: 10, wordBreak: 'break-all' }}>
                    {pkg.content_hash}
                  </Text>
                </Descriptions.Item>
              )}
            </Descriptions>

            <Collapse
              ghost
              size="small"
              defaultActiveKey={['plan', 'sources']}
              style={{ marginTop: 12 }}
              items={[
                {
                  key: 'plan',
                  label: <Text strong style={{ fontSize: 13 }}>Deployment Plan</Text>,
                  children: <DeploymentPlanView pkg={pkg} />,
                },
                {
                  key: 'sources',
                  label: <Text strong style={{ fontSize: 13 }}>Sources</Text>,
                  children: <SourcesView pkg={pkg} />,
                },
              ]}
            />
          </aside>
        )}
      </div>
    </div>
  );
}

// ── Sub-views ──

function DeploymentPlanView({ pkg }: { pkg: PackageDetail }) {
  const plan = pkg.manifest.deployment_plan;
  if (!plan) return <Text type="secondary" style={{ fontSize: 12 }}>No plan in manifest.</Text>;
  const resources = plan.agentcore_resources ?? [];
  return (
    <div>
      {resources.length > 0 && (
        <div style={{ marginBottom: 8 }}>
          <Text type="secondary" style={{ fontSize: 11, display: 'block', marginBottom: 4 }}>
            AgentCore resources
          </Text>
          <Space size={4} wrap>
            {resources.map((r) => <Tag key={r} color="blue" style={{ fontSize: 11 }}>{r}</Tag>)}
          </Space>
        </div>
      )}
      {plan.estimated_cost_per_invocation_usd != null && (
        <Text type="secondary" style={{ fontSize: 11 }}>
          Est. cost/invocation: <Text code>${plan.estimated_cost_per_invocation_usd}</Text>
        </Text>
      )}
    </div>
  );
}

function SourcesView({ pkg }: { pkg: PackageDetail }) {
  const sources = pkg.manifest.sources ?? {};
  const groups: Array<[string, Array<{ id: string; name?: string }>]> = [
    ['Skills', sources.skills ?? []],
    ['MCPs', sources.mcps ?? []],
    ['Guardrails', sources.guardrails ?? []],
    ['Policies', sources.policies ?? []],
  ];
  return (
    <div>
      {groups.map(([label, items]) => (
        <div key={label} style={{ marginBottom: 8 }}>
          <Text type="secondary" style={{ fontSize: 11, display: 'block', marginBottom: 4 }}>
            {label} ({items.length})
          </Text>
          {items.length === 0 ? (
            <Text type="secondary" style={{ fontSize: 11 }}>—</Text>
          ) : (
            <Space direction="vertical" size={2} style={{ width: '100%' }}>
              {items.map((it) => (
                <Text key={it.id} style={{ fontSize: 11 }}>
                  {it.name || it.id}
                </Text>
              ))}
            </Space>
          )}
        </div>
      ))}
    </div>
  );
}
