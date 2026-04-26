import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '../client';

interface Credential {
  id: string;
  user_id: string;
  name: string;
  provider: string;
  masked_key: string;
  region: string;
  status: string;
  created_at: string;
  updated_at: string;
}

interface CredentialCreate {
  name: string;
  provider: string;
  access_key_id: string;
  secret_access_key: string;
  region: string;
}

interface BedrockModel {
  model_id: string;
  model_name: string;
  provider: string;
  input_price_per_1k: number;
  output_price_per_1k: number;
  max_tokens: number;
  supports_tools: boolean;
  supports_vision: boolean;
  supports_streaming: boolean;
}

export function useCredentials() {
  return useQuery({
    queryKey: ['credentials'],
    queryFn: () => apiClient.get<{ items: Credential[]; total: number }>('/api/v1/credentials').then((r) => r.data),
  });
}

export function useCreateCredential() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: CredentialCreate) =>
      apiClient.post<Credential>('/api/v1/credentials', data).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['credentials'] }),
  });
}

export function useDeleteCredential() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiClient.delete(`/api/v1/credentials/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['credentials'] }),
  });
}

export function useBedrockModels() {
  return useQuery({
    queryKey: ['bedrock-models'],
    queryFn: () => apiClient.get<{ models: BedrockModel[] }>('/api/v1/resources/bedrock-models').then((r) => r.data),
  });
}

export function useScanResources() {
  return useMutation({
    mutationFn: (credentialId?: string) =>
      apiClient.post('/api/v1/resources/scan', null, { params: { credential_id: credentialId } }).then((r) => r.data),
  });
}

export function useResources() {
  return useQuery({
    queryKey: ['resources'],
    queryFn: () => apiClient.get('/api/v1/resources').then((r) => r.data),
  });
}

// ── Runtime roles (IAM roles assumed by deployed AI systems) ──

export interface RuntimeRole {
  id: string;
  user_id: string;
  workspace_id: string;
  arn: string;
  name: string;
  source: 'byo' | 'scoped_template' | 'default';
  description: string | null;
  created_at: string;
  updated_at: string;
}

export function useWorkspaceRuntimeRoles(workspaceId: string | undefined) {
  return useQuery({
    queryKey: ['runtime-roles', workspaceId],
    queryFn: () =>
      apiClient
        .get<{ items: RuntimeRole[]; total: number }>('/api/v1/credentials/roles', {
          params: { workspace_id: workspaceId },
        })
        .then((r) => r.data),
    enabled: !!workspaceId,
  });
}

export function useRegisterRuntimeRole() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      workspace_id: string;
      arn: string;
      name: string;
      description?: string;
    }) =>
      apiClient.post<RuntimeRole>('/api/v1/credentials/roles', body).then((r) => r.data),
    onSuccess: (data) =>
      qc.invalidateQueries({ queryKey: ['runtime-roles', data.workspace_id] }),
  });
}

export function useCreateScopedTemplateRole() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      workspace_id: string;
      name: string;
      allow_bedrock_invoke?: boolean;
      allow_kb_retrieve?: boolean;
      allow_s3_workspace_data?: boolean;
      allow_dynamodb_memory?: boolean;
      allow_secrets_workspace?: boolean;
    }) =>
      apiClient
        .post<RuntimeRole>('/api/v1/credentials/roles/scoped-template', body)
        .then((r) => r.data),
    onSuccess: (data) =>
      qc.invalidateQueries({ queryKey: ['runtime-roles', data.workspace_id] }),
  });
}

export function useDeleteRuntimeRole() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id }: { id: string; workspace_id: string }) =>
      apiClient.delete(`/api/v1/credentials/roles/${id}`),
    onSuccess: (_, vars) =>
      qc.invalidateQueries({ queryKey: ['runtime-roles', vars.workspace_id] }),
  });
}
