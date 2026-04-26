# Component Model: Knowledge Base Service

## 1. Overview

Manages the lifecycle of knowledge bases used by MOBs and distributed by admins. Handles document ingestion, indexing, integration with Amazon Bedrock Knowledge Bases, and access control.

## 2. Mapped User Stories

- **EP-04**: US-0402 (MOB knowledge base config)
- **EP-12**: US-1202 (admin distribute public knowledge bases)

## 3. Responsibilities

1. **Knowledge Base CRUD**: create, update, delete knowledge base definitions.
2. **Document Ingestion**: accept documents from S3 paths or manual upload.
3. **Indexing**: trigger and track indexing via Bedrock Knowledge Bases or custom pipelines.
4. **Access Control**: manage which MOBs and Agents can access which knowledge bases.
5. **Organization Distribution**: admin-published public knowledge bases scoped to departments.
6. **Version Sync**: when public KB content updates, ensure all consumers see latest version.

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| Database | Aurora PostgreSQL — KB metadata, access mappings |
| Document Storage | S3 — source documents (PDF, Word, TXT, Markdown) |
| Vector Index | Amazon Bedrock Knowledge Base (backed by OpenSearch Serverless) |
| Ingestion | S3 events → Lambda → Bedrock KB sync API |

## 5. API Surface

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/knowledge-bases | List user's KBs + accessible public KBs | US-0402 |
| POST | /api/v1/knowledge-bases | Create knowledge base | US-0402 |
| GET | /api/v1/knowledge-bases/:id | Get KB detail + index status | US-0402 |
| PUT | /api/v1/knowledge-bases/:id | Update KB | US-0402 |
| DELETE | /api/v1/knowledge-bases/:id | Delete KB | US-0402 |
| POST | /api/v1/knowledge-bases/:id/documents | Upload documents | US-0402 |
| POST | /api/v1/knowledge-bases/:id/reindex | Trigger re-indexing | US-0402 |
| POST | /api/v1/admin/knowledge-bases | Create org-level public KB | US-1202 |
| PUT | /api/v1/admin/knowledge-bases/:id/publish | Publish public KB | US-1202 |

### Internal APIs

| Method | Description | Callers |
|--------|-------------|---------|
| `Query(kbId, queryText, topK)` | RAG retrieval | Deployment Runtime (Agent execution) |

## 6. Data Model

```
KnowledgeBase {
  id: UUID (PK)
  owner_id: UUID
  owner_type: Enum(user, organization)
  name: String
  description: Text
  category: String
  source_type: Enum(s3_path, manual_upload, bedrock_kb)
  source_config: JSONB       // { s3_bucket, s3_prefix } or { bedrock_kb_id }
  scope: JSONB?              // For org KBs: { departments, roles }
  status: Enum(draft, indexing, ready, error, published)
  document_count: Int
  bedrock_kb_id: String?     // Bedrock Knowledge Base resource ID
  last_indexed_at: Timestamp?
  created_at, updated_at: Timestamp
}
```

## 7. Indexing Flow

```
Document uploaded → S3 PutObject
    → S3 Event Notification
        → Lambda: call Bedrock KB StartIngestionJob
            → Bedrock KB indexes documents
                → Callback or poll → update KB status
                    → EventBridge: KnowledgeBaseIndexed
```

## 8. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `KnowledgeBaseCreated` | New KB | Audit |
| `KnowledgeBaseIndexed` | Indexing complete | Notification, BFF |
| `KnowledgeBasePublished` | Org KB published | Audit, Notification |

## 9. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 0.5 vCPU / 1GB |
| Min / Max tasks | 2 / 4 |
