/**
 * React-Query hooks for the Dept-Admin Workstation (Phase 6 of the
 * dept-admin-workstation feature).
 *
 * Backends covered:
 *   - core-domain   /api/v1/kb-build/*          (Bedrock KB + Kendra)
 *   - system-gen    /api/v1/tool-coder/*        (NLP coding agent + Monaco save + zip upload)
 *   - deployment    /api/v1/tool-deploy/*       (CodeBuild → Lambda)
 *   - deployment    /api/v1/tool-playground/*   (test invoke + history)
 *
 * All routes are dept-admin scoped on the backend; UI just calls them.
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

// ─────────────────────────────────────────────────────────────────────────────
// Dept KBs (governance rows — list to pick a parent for Bedrock build)
// ─────────────────────────────────────────────────────────────────────────────

export interface DeptKnowledgeBase {
  id: string;
  department: string;
  name: string;
  description: string | null;
  source_type: string;
  source_config: Record<string, unknown> | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export function useDeptKnowledgeBases() {
  return useQuery({
    queryKey: ['dept', 'knowledge-bases'],
    queryFn: () =>
      apiClient.get<DeptKnowledgeBase[]>('/api/v1/dept/knowledge-bases').then((r) => r.data),
  });
}

// ─────────────────────────────────────────────────────────────────────────────
// Bedrock KB build
// ─────────────────────────────────────────────────────────────────────────────

export interface BedrockKbCreateInput {
  dept_kb_id: string;
  name: string;
  description?: string;
  role_arn: string;
  embedding_model_arn: string;
  vector_store_type: 's3_vectors' | 'opensearch_serverless' | 'aurora_pgvector';
  vector_store_config: Record<string, unknown>;
}

export interface KbDataSourceCreateInput {
  name: string;
  s3_bucket: string;
  s3_prefix?: string;
  inclusion_prefixes?: string[];
  exclusion_prefixes?: string[];
  chunking_config?: Record<string, unknown>;
}

export interface KendraRegisterInput {
  dept_kb_id: string;
  name: string;
  description?: string;
  kendra_index_id: string;
}

export function useCreateBedrockKb() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: BedrockKbCreateInput) =>
      apiClient.post('/api/v1/kb-build/bedrock/knowledge-bases', body).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['dept', 'knowledge-bases'] }),
  });
}

export function useAddKbDataSource(kbId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: KbDataSourceCreateInput) =>
      apiClient
        .post(`/api/v1/kb-build/bedrock/knowledge-bases/${kbId}/data-sources`, body)
        .then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['kb-build', 'data-sources', kbId] }),
  });
}

export function useStartIngestion() {
  return useMutation({
    mutationFn: ({ kbId, dataSourceId }: { kbId: string; dataSourceId: string }) =>
      apiClient
        .post(
          `/api/v1/kb-build/bedrock/knowledge-bases/${kbId}/data-sources/${dataSourceId}/ingest`,
        )
        .then((r) => r.data),
  });
}

export function useIngestionJob(jobId: string | null) {
  return useQuery({
    queryKey: ['kb-build', 'ingestion-job', jobId],
    queryFn: () =>
      apiClient.get(`/api/v1/kb-build/bedrock/ingestion-jobs/${jobId}`).then((r) => r.data),
    enabled: Boolean(jobId),
    refetchInterval: (q) => {
      const s = (q.state.data as { status?: string } | undefined)?.status;
      // Poll while a job is running; stop once terminal so we don't hammer Bedrock.
      return s === 'starting' || s === 'in_progress' ? 3_000 : false;
    },
  });
}

export function useRegisterKendraIndex() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: KendraRegisterInput) =>
      apiClient.post('/api/v1/kb-build/kendra/register', body).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['dept', 'knowledge-bases'] }),
  });
}

// ─────────────────────────────────────────────────────────────────────────────
// Tool coding agent (system-generator)
// ─────────────────────────────────────────────────────────────────────────────

export interface CodingSession {
  id: string;
  tool_id: string;
  status: 'active' | 'committed' | 'abandoned';
  workspace_s3_bucket: string;
  workspace_s3_prefix: string;
  committed_artifact_id: string | null;
  last_message_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CodingMessage {
  id: string;
  role: 'user' | 'assistant' | 'tool_result' | 'system';
  content: Record<string, unknown>;
  tool_use_id: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  created_at: string;
}

export function useCreateCodingSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (toolId: string) =>
      apiClient
        .post<CodingSession>('/api/v1/tool-coder/sessions', { tool_id: toolId })
        .then((r) => r.data),
    onSuccess: (data) =>
      qc.invalidateQueries({ queryKey: ['tool-coder', 'sessions', data.tool_id] }),
  });
}

export function useCodingSession(sessionId: string | null) {
  return useQuery({
    queryKey: ['tool-coder', 'session', sessionId],
    queryFn: () =>
      apiClient
        .get<CodingSession>(`/api/v1/tool-coder/sessions/${sessionId}`)
        .then((r) => r.data),
    enabled: Boolean(sessionId),
  });
}

export function useCodingMessages(sessionId: string | null) {
  return useQuery({
    queryKey: ['tool-coder', 'messages', sessionId],
    queryFn: () =>
      apiClient
        .get<CodingMessage[]>(`/api/v1/tool-coder/sessions/${sessionId}/messages`)
        .then((r) => r.data),
    enabled: Boolean(sessionId),
  });
}

export function useSaveCodingFile(sessionId: string) {
  return useMutation({
    mutationFn: (body: { path: string; content: string }) =>
      apiClient
        .patch(`/api/v1/tool-coder/sessions/${sessionId}/files`, body)
        .then((r) => r.data),
  });
}

export function useUploadCodingZip(sessionId: string) {
  return useMutation({
    mutationFn: (file: File) => {
      const fd = new FormData();
      fd.append('file', file);
      return apiClient
        .post(`/api/v1/tool-coder/sessions/${sessionId}/upload-zip`, fd, {
          headers: { 'Content-Type': 'multipart/form-data' },
        })
        .then((r) => r.data);
    },
  });
}

export function useCommitCodingSession(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { runtime: string; handler: string; source: string; version_id?: string }) =>
      apiClient
        .post(`/api/v1/tool-coder/sessions/${sessionId}/commit`, body)
        .then((r) => r.data),
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: ['tool-coder', 'session', sessionId] }),
  });
}

// ─────────────────────────────────────────────────────────────────────────────
// Lambda deploy (CodeBuild per-tool)
// ─────────────────────────────────────────────────────────────────────────────

export interface ToolDeploymentInput {
  tool_id: string;
  version_id: string;
  artifact_id: string;
  lambda_timeout_seconds?: number;
  lambda_memory_mb?: number;
  lambda_env?: Record<string, string>;
}

export interface ToolDeployment {
  id: string;
  tool_id: string;
  artifact_id: string;
  lambda_function_name: string;
  lambda_function_arn?: string;
  codebuild_build_id?: string;
  status: 'pending' | 'building' | 'deploying' | 'succeeded' | 'failed' | 'cancelled';
  logs_tail?: string | null;
  error_message?: string | null;
}

export function useStartToolDeploy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ToolDeploymentInput) =>
      apiClient
        .post<ToolDeployment>('/api/v1/tool-deploy/deployments', body)
        .then((r) => r.data),
    onSuccess: (data) =>
      qc.invalidateQueries({ queryKey: ['tool-deploy', data.tool_id] }),
  });
}

export function useToolDeployment(deploymentId: string | null) {
  return useQuery({
    queryKey: ['tool-deploy', 'deployment', deploymentId],
    queryFn: () =>
      apiClient
        .get<ToolDeployment>(`/api/v1/tool-deploy/deployments/${deploymentId}`)
        .then((r) => r.data),
    enabled: Boolean(deploymentId),
    refetchInterval: (q) => {
      const s = (q.state.data as ToolDeployment | undefined)?.status;
      return s && ['pending', 'building', 'deploying'].includes(s) ? 3_000 : false;
    },
  });
}

// ─────────────────────────────────────────────────────────────────────────────
// Tool playground (test invoke)
// ─────────────────────────────────────────────────────────────────────────────

export interface TestRunSummary {
  id: string;
  status: 'running' | 'succeeded' | 'failed' | 'timed_out';
  duration_ms: number | null;
  memory_used_mb: number | null;
  error_type: string | null;
  started_at: string;
  completed_at: string | null;
}

export interface TestRunDetail extends TestRunSummary {
  tool_id: string;
  deployment_id: string;
  invoked_by: string;
  request_payload: Record<string, unknown> | null;
  response_payload: Record<string, unknown> | null;
  log_tail: string | null;
  error_message: string | null;
  billed_duration_ms: number | null;
}

export interface InvokeResult {
  id: string;
  deployment_id: string;
  status: string;
  status_code: number;
  function_error: string | null;
  response: Record<string, unknown> | null;
  log_tail: string | null;
  duration_ms: number | null;
  billed_duration_ms: number | null;
  memory_used_mb: number | null;
}

export function usePlaygroundLimits() {
  return useQuery({
    queryKey: ['tool-playground', 'limits'],
    queryFn: () =>
      apiClient
        .get<{ max_payload_bytes: number; invoke_timeout_seconds: number }>(
          '/api/v1/tool-playground/limits',
        )
        .then((r) => r.data),
    staleTime: 5 * 60 * 1000,
  });
}

export function useInvokeTool(deploymentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: Record<string, unknown>) =>
      apiClient
        .post<InvokeResult>(`/api/v1/tool-playground/deployments/${deploymentId}/invoke`, {
          payload,
        })
        .then((r) => r.data),
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: ['tool-playground', 'runs', deploymentId] }),
  });
}

export function useTestRuns(deploymentId: string | null, limit = 20) {
  return useQuery({
    queryKey: ['tool-playground', 'runs', deploymentId, limit],
    queryFn: () =>
      apiClient
        .get<TestRunSummary[]>(`/api/v1/tool-playground/deployments/${deploymentId}/runs`, {
          params: { limit },
        })
        .then((r) => r.data),
    enabled: Boolean(deploymentId),
  });
}

export function useTestRun(runId: string | null) {
  return useQuery({
    queryKey: ['tool-playground', 'run', runId],
    queryFn: () =>
      apiClient.get<TestRunDetail>(`/api/v1/tool-playground/runs/${runId}`).then((r) => r.data),
    enabled: Boolean(runId),
  });
}
