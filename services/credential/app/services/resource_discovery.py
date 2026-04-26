"""AWS resource discovery service — real boto3 API calls with Redis caching."""

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

RETRY_CONFIG = Config(retries={"max_attempts": 2, "mode": "adaptive"}, connect_timeout=5, read_timeout=15)
CACHE_TTL = 300  # 5 minutes


def _fmt_size(size_bytes: int | None) -> str:
    """Human-readable size string."""
    if size_bytes is None:
        return "Unknown"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(size_bytes) < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} PB"


def _fmt_count(n: int | None) -> str:
    if n is None:
        return "—"
    return f"{n:,}"


class ResourceDiscoveryService:
    """Discover real AWS resources using stored credentials."""

    def __init__(self, redis, user_credentials: list[dict] | None = None):
        self.redis = redis
        self._user_creds = user_credentials or []

    async def trigger_scan(self, user_id: str, credential_id: str) -> dict:
        """Trigger a full resource scan. Results cached in Redis."""
        scan_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)

        # For now, scan synchronously (fast enough for demo; could be async task later)
        try:
            resources = await self._discover_all(user_id)
            cache_key = f"a2tw:resources:{user_id}"
            await self.redis.setex(cache_key, CACHE_TTL, json.dumps({
                "resources": resources,
                "scan_id": scan_id,
                "scanned_at": now.isoformat(),
            }))
            return {
                "scan_id": scan_id,
                "status": "completed",
                "resource_count": len(resources),
                "scanned_at": now.isoformat(),
            }
        except Exception:
            logger.exception("Resource scan failed for user %s", user_id)
            return {"scan_id": scan_id, "status": "failed", "resource_count": 0, "error": "Scan failed"}

    async def get_resources(self, user_id: str) -> dict:
        """Get cached resources or run a fresh scan."""
        cache_key = f"a2tw:resources:{user_id}"
        cached = await self.redis.get(cache_key)
        if cached:
            return json.loads(cached)

        # No cache — do a live scan
        resources = await self._discover_all(user_id)
        result = {
            "resources": resources,
            "scan_id": None,
            "scanned_at": datetime.now(timezone.utc).isoformat(),
        }
        await self.redis.setex(cache_key, CACHE_TTL, json.dumps(result))
        return result

    async def get_resource_detail(self, resource_type: str, resource_id: str) -> dict | None:
        """Get detailed info for a single resource."""
        try:
            return await self._get_detail(resource_type, resource_id)
        except Exception:
            logger.warning("Failed to get detail for %s/%s", resource_type, resource_id, exc_info=True)
            return None

    # ── Discovery per resource type ────────────────────────────────────

    async def _discover_all(self, user_id: str) -> list[dict]:
        """Run all discovery scanners and merge results."""
        import asyncio
        loop = asyncio.get_running_loop()

        # Run all scanners in parallel threads (boto3 is sync)
        scanners = [
            self._scan_s3,
            self._scan_bedrock_models,
            self._scan_bedrock_knowledge_bases,
            self._scan_bedrock_agents,
            self._scan_bedrock_guardrails,
            self._scan_dynamodb,
            self._scan_lambda,
            self._scan_secrets_manager,
            self._scan_sqs,
            self._scan_ec2,
            self._scan_ecs,
            self._scan_rds,
            self._scan_opensearch,
        ]

        results = []
        for scanner in scanners:
            try:
                items = await loop.run_in_executor(None, scanner)
                results.extend(items)
            except Exception:
                logger.warning("Scanner %s failed", scanner.__name__, exc_info=True)
        return results

    def _client(self, service: str, region: str = "us-east-1"):
        """Create a boto3 client. Uses stored user credentials first, falls back to task role."""
        if self._user_creds:
            cred = self._user_creds[0]
            return boto3.client(
                service,
                region_name=region or cred.get("region", "us-east-1"),
                aws_access_key_id=cred["access_key_id"],
                aws_secret_access_key=cred["secret_access_key"],
                config=RETRY_CONFIG,
            )
        # Fallback: use ECS task role / environment credentials
        return boto3.client(service, region_name=region, config=RETRY_CONFIG)

    # ── S3 ─────────────────────────────────────────────────────────────

    def _scan_s3(self) -> list[dict]:
        s3 = self._client("s3")
        resources = []
        try:
            resp = s3.list_buckets()
            for b in resp.get("Buckets", []):
                name = b["Name"]
                created = b.get("CreationDate")
                # Get region
                try:
                    loc = s3.get_bucket_location(Bucket=name)
                    region = loc.get("LocationConstraint") or "us-east-1"
                except ClientError:
                    region = "us-east-1"

                resources.append({
                    "resource_type": "s3_bucket",
                    "category": "Storage",
                    "subcategory": "S3",
                    "name": name,
                    "arn": f"arn:aws:s3:::{name}",
                    "region": region,
                    "summary": f"S3 bucket in {region}",
                    "details": {
                        "created": created.isoformat() if created else None,
                    },
                })
        except ClientError:
            logger.warning("S3 list_buckets failed", exc_info=True)
        return resources

    # ── Bedrock Models ─────────────────────────────────────────────────

    def _scan_bedrock_models(self) -> list[dict]:
        bedrock = self._client("bedrock")
        resources = []
        try:
            resp = bedrock.list_foundation_models()
            for m in resp.get("modelSummaries", []):
                mid = m.get("modelId", "")
                status = m.get("modelLifecycle", {}).get("status", "")
                if status != "ACTIVE":
                    continue
                provider = m.get("providerName", "")
                name = m.get("modelName", mid)
                modalities_in = m.get("inputModalities", [])
                modalities_out = m.get("outputModalities", [])
                streaming = m.get("responseStreamingSupported", False)
                inference = m.get("inferenceTypesSupported", [])

                caps = []
                if "TEXT" in modalities_in and "TEXT" in modalities_out:
                    caps.append("Text")
                if "IMAGE" in modalities_in:
                    caps.append("Vision")
                if "EMBEDDING" in modalities_out:
                    caps.append("Embeddings")
                if streaming:
                    caps.append("Streaming")

                resources.append({
                    "resource_type": "bedrock_model",
                    "category": "LLM",
                    "subcategory": provider or "Other",
                    "name": name,
                    "arn": f"arn:aws:bedrock::foundation-model/{mid}",
                    "region": "global",
                    "summary": f"{provider} — {', '.join(caps)}" if caps else provider,
                    "details": {
                        "model_id": mid,
                        "provider": provider,
                        "input_modalities": modalities_in,
                        "output_modalities": modalities_out,
                        "streaming": streaming,
                        "inference_types": inference,
                        "capabilities": caps,
                    },
                })
        except ClientError:
            logger.warning("Bedrock list_foundation_models failed", exc_info=True)
        return resources

    # ── Bedrock Knowledge Bases ────────────────────────────────────────

    def _scan_bedrock_knowledge_bases(self) -> list[dict]:
        agent = self._client("bedrock-agent")
        resources = []
        try:
            resp = agent.list_knowledge_bases(maxResults=50)
            for kb in resp.get("knowledgeBaseSummaries", []):
                kb_id = kb.get("knowledgeBaseId", "")
                name = kb.get("name", kb_id)
                status = kb.get("status", "UNKNOWN")
                description = kb.get("description", "")
                updated = kb.get("updatedAt")

                resources.append({
                    "resource_type": "knowledge_base",
                    "category": "Knowledge",
                    "subcategory": "Bedrock KB",
                    "name": name,
                    "arn": f"arn:aws:bedrock:us-east-1::knowledge-base/{kb_id}",
                    "region": "us-east-1",
                    "summary": description[:100] if description else f"Knowledge base — {status.lower()}",
                    "details": {
                        "kb_id": kb_id,
                        "status": status,
                        "description": description,
                        "updated_at": updated.isoformat() if updated else None,
                    },
                })
        except ClientError:
            logger.warning("Bedrock list_knowledge_bases failed", exc_info=True)
        return resources

    # ── Bedrock Agents ─────────────────────────────────────────────────

    def _scan_bedrock_agents(self) -> list[dict]:
        agent = self._client("bedrock-agent")
        resources = []
        try:
            resp = agent.list_agents(maxResults=50)
            for a in resp.get("agentSummaries", []):
                aid = a.get("agentId", "")
                name = a.get("agentName", aid)
                status = a.get("agentStatus", "UNKNOWN")
                description = a.get("description", "")
                updated = a.get("updatedAt")

                resources.append({
                    "resource_type": "bedrock_agent",
                    "category": "AI Agent",
                    "subcategory": "Bedrock Agent",
                    "name": name,
                    "arn": f"arn:aws:bedrock:us-east-1::agent/{aid}",
                    "region": "us-east-1",
                    "summary": description[:100] if description else f"Bedrock Agent — {status.lower()}",
                    "details": {
                        "agent_id": aid,
                        "status": status,
                        "description": description,
                        "updated_at": updated.isoformat() if updated else None,
                    },
                })
        except ClientError:
            logger.warning("Bedrock list_agents failed", exc_info=True)
        return resources

    # ── Bedrock Guardrails ─────────────────────────────────────────────

    def _scan_bedrock_guardrails(self) -> list[dict]:
        bedrock = self._client("bedrock")
        resources = []
        try:
            resp = bedrock.list_guardrails(maxResults=50)
            for g in resp.get("guardrails", []):
                gid = g.get("id", "")
                name = g.get("name", gid)
                status = g.get("status", "UNKNOWN")
                version = g.get("version", "DRAFT")

                resources.append({
                    "resource_type": "bedrock_guardrail",
                    "category": "Security",
                    "subcategory": "Guardrail",
                    "name": name,
                    "arn": f"arn:aws:bedrock:us-east-1::guardrail/{gid}",
                    "region": "us-east-1",
                    "summary": f"Guardrail v{version} — {status.lower()}",
                    "details": {
                        "guardrail_id": gid,
                        "status": status,
                        "version": version,
                    },
                })
        except ClientError:
            logger.warning("Bedrock list_guardrails failed", exc_info=True)
        return resources

    # ── DynamoDB ───────────────────────────────────────────────────────

    def _scan_dynamodb(self) -> list[dict]:
        ddb = self._client("dynamodb")
        resources = []
        try:
            resp = ddb.list_tables(Limit=50)
            for table_name in resp.get("TableNames", []):
                try:
                    desc = ddb.describe_table(TableName=table_name)["Table"]
                    items = desc.get("ItemCount", 0)
                    size = desc.get("TableSizeBytes", 0)
                    status = desc.get("TableStatus", "UNKNOWN")
                    arn = desc.get("TableArn", "")

                    resources.append({
                        "resource_type": "dynamodb_table",
                        "category": "Database",
                        "subcategory": "DynamoDB",
                        "name": table_name,
                        "arn": arn,
                        "region": "us-east-1",
                        "summary": f"{_fmt_count(items)} items, {_fmt_size(size)}",
                        "details": {
                            "item_count": items,
                            "size_bytes": size,
                            "size_human": _fmt_size(size),
                            "status": status,
                            "key_schema": [
                                {"name": k["AttributeName"], "type": k["KeyType"]}
                                for k in desc.get("KeySchema", [])
                            ],
                        },
                    })
                except ClientError:
                    continue
        except ClientError:
            logger.warning("DynamoDB list_tables failed", exc_info=True)
        return resources

    # ── Lambda Functions ───────────────────────────────────────────────

    def _scan_lambda(self) -> list[dict]:
        lam = self._client("lambda")
        resources = []
        try:
            resp = lam.list_functions(MaxItems=50)
            for fn in resp.get("Functions", []):
                name = fn.get("FunctionName", "")
                runtime = fn.get("Runtime", "unknown")
                description = fn.get("Description", "")
                arn = fn.get("FunctionArn", "")
                memory = fn.get("MemorySize", 0)
                timeout = fn.get("Timeout", 0)

                resources.append({
                    "resource_type": "lambda_function",
                    "category": "Compute",
                    "subcategory": "Lambda",
                    "name": name,
                    "arn": arn,
                    "region": "us-east-1",
                    "summary": f"{runtime} — {description[:60]}" if description else f"{runtime}, {memory}MB, {timeout}s timeout",
                    "details": {
                        "runtime": runtime,
                        "description": description,
                        "memory_mb": memory,
                        "timeout_seconds": timeout,
                        "handler": fn.get("Handler", ""),
                        "last_modified": fn.get("LastModified", ""),
                    },
                })
        except ClientError:
            logger.warning("Lambda list_functions failed", exc_info=True)
        return resources

    # ── Secrets Manager ────────────────────────────────────────────────

    def _scan_secrets_manager(self) -> list[dict]:
        sm = self._client("secretsmanager")
        resources = []
        try:
            resp = sm.list_secrets(MaxResults=50)
            for s in resp.get("SecretList", []):
                name = s.get("Name", "")
                arn = s.get("ARN", "")
                description = s.get("Description", "")
                last_rotated = s.get("LastRotatedDate")

                resources.append({
                    "resource_type": "secret",
                    "category": "Security",
                    "subcategory": "Secrets Manager",
                    "name": name,
                    "arn": arn,
                    "region": "us-east-1",
                    "summary": description[:80] if description else "Managed secret",
                    "details": {
                        "description": description,
                        "last_rotated": last_rotated.isoformat() if last_rotated else "Never",
                        "rotation_enabled": s.get("RotationEnabled", False),
                    },
                })
        except ClientError:
            logger.warning("SecretsManager list_secrets failed", exc_info=True)
        return resources

    # ── SQS Queues ─────────────────────────────────────────────────────

    def _scan_sqs(self) -> list[dict]:
        sqs = self._client("sqs")
        resources = []
        try:
            resp = sqs.list_queues()
            for url in resp.get("QueueUrls", []):
                name = url.split("/")[-1]
                try:
                    attrs = sqs.get_queue_attributes(
                        QueueUrl=url,
                        AttributeNames=["QueueArn", "ApproximateNumberOfMessages"],
                    )["Attributes"]
                    arn = attrs.get("QueueArn", "")
                    msg_count = int(attrs.get("ApproximateNumberOfMessages", 0))
                except ClientError:
                    arn = ""
                    msg_count = 0

                resources.append({
                    "resource_type": "sqs_queue",
                    "category": "Messaging",
                    "subcategory": "SQS",
                    "name": name,
                    "arn": arn,
                    "region": "us-east-1",
                    "summary": f"{_fmt_count(msg_count)} messages in queue",
                    "details": {
                        "queue_url": url,
                        "approximate_messages": msg_count,
                    },
                })
        except ClientError:
            logger.warning("SQS list_queues failed", exc_info=True)
        return resources

    # ── EC2 Instances ───────────────────────────────────────────────────

    def _scan_ec2(self) -> list[dict]:
        ec2 = self._client("ec2")
        resources = []
        try:
            resp = ec2.describe_instances(MaxResults=50)
            for reservation in resp.get("Reservations", []):
                for inst in reservation.get("Instances", []):
                    iid = inst.get("InstanceId", "")
                    state = inst.get("State", {}).get("Name", "unknown")
                    itype = inst.get("InstanceType", "")
                    name_tag = ""
                    for tag in inst.get("Tags", []):
                        if tag["Key"] == "Name":
                            name_tag = tag["Value"]
                            break

                    resources.append({
                        "resource_type": "ec2_instance",
                        "category": "Compute",
                        "subcategory": "EC2",
                        "name": name_tag or iid,
                        "arn": f"arn:aws:ec2:us-east-1::instance/{iid}",
                        "region": inst.get("Placement", {}).get("AvailabilityZone", "us-east-1")[:-1],
                        "summary": f"{itype} — {state}",
                        "details": {
                            "instance_id": iid,
                            "instance_type": itype,
                            "state": state,
                            "private_ip": inst.get("PrivateIpAddress", ""),
                            "launch_time": inst.get("LaunchTime", "").isoformat() if hasattr(inst.get("LaunchTime", ""), "isoformat") else "",
                        },
                    })
        except ClientError:
            logger.warning("EC2 describe_instances failed", exc_info=True)
        return resources

    # ── ECS Clusters & Services ────────────────────────────────────────

    def _scan_ecs(self) -> list[dict]:
        ecs = self._client("ecs")
        resources = []
        try:
            clusters = ecs.list_clusters().get("clusterArns", [])
            if clusters:
                desc = ecs.describe_clusters(clusters=clusters[:10])
                for c in desc.get("clusters", []):
                    name = c.get("clusterName", "")
                    running = c.get("runningTasksCount", 0)
                    services = c.get("activeServicesCount", 0)
                    status = c.get("status", "")

                    resources.append({
                        "resource_type": "ecs_cluster",
                        "category": "Compute",
                        "subcategory": "ECS",
                        "name": name,
                        "arn": c.get("clusterArn", ""),
                        "region": "us-east-1",
                        "summary": f"{services} services, {running} running tasks — {status.lower()}",
                        "details": {
                            "status": status,
                            "running_tasks": running,
                            "pending_tasks": c.get("pendingTasksCount", 0),
                            "active_services": services,
                            "registered_instances": c.get("registeredContainerInstancesCount", 0),
                        },
                    })

                    # List services in this cluster
                    try:
                        svc_arns = ecs.list_services(cluster=name, maxResults=20).get("serviceArns", [])
                        if svc_arns:
                            svc_desc = ecs.describe_services(cluster=name, services=svc_arns)
                            for s in svc_desc.get("services", []):
                                sname = s.get("serviceName", "")
                                resources.append({
                                    "resource_type": "ecs_service",
                                    "category": "Compute",
                                    "subcategory": "ECS",
                                    "name": f"{name}/{sname}",
                                    "arn": s.get("serviceArn", ""),
                                    "region": "us-east-1",
                                    "summary": f"{s.get('runningCount', 0)}/{s.get('desiredCount', 0)} tasks — {s.get('status', '').lower()}",
                                    "details": {
                                        "cluster": name,
                                        "launch_type": s.get("launchType", ""),
                                        "desired_count": s.get("desiredCount", 0),
                                        "running_count": s.get("runningCount", 0),
                                        "status": s.get("status", ""),
                                    },
                                })
                    except ClientError:
                        pass
        except ClientError:
            logger.warning("ECS scan failed", exc_info=True)
        return resources

    # ── RDS Instances & Clusters ───────────────────────────────────────

    def _scan_rds(self) -> list[dict]:
        rds = self._client("rds")
        resources = []
        try:
            # Aurora clusters
            resp = rds.describe_db_clusters(MaxRecords=20)
            for c in resp.get("DBClusters", []):
                name = c.get("DBClusterIdentifier", "")
                engine = c.get("Engine", "")
                engine_ver = c.get("EngineVersion", "")
                status = c.get("Status", "")
                members = len(c.get("DBClusterMembers", []))

                resources.append({
                    "resource_type": "rds_cluster",
                    "category": "Database",
                    "subcategory": "Aurora",
                    "name": name,
                    "arn": c.get("DBClusterArn", ""),
                    "region": "us-east-1",
                    "summary": f"{engine} {engine_ver} — {members} members, {status.lower()}",
                    "details": {
                        "engine": engine,
                        "engine_version": engine_ver,
                        "status": status,
                        "members": members,
                        "endpoint": c.get("Endpoint", ""),
                        "port": c.get("Port", 0),
                        "multi_az": c.get("MultiAZ", False),
                    },
                })
        except ClientError:
            logger.warning("RDS describe_db_clusters failed", exc_info=True)

        try:
            # RDS instances
            resp = rds.describe_db_instances(MaxRecords=20)
            for i in resp.get("DBInstances", []):
                name = i.get("DBInstanceIdentifier", "")
                engine = i.get("Engine", "")
                iclass = i.get("DBInstanceClass", "")
                status = i.get("DBInstanceStatus", "")

                resources.append({
                    "resource_type": "rds_instance",
                    "category": "Database",
                    "subcategory": "RDS",
                    "name": name,
                    "arn": i.get("DBInstanceArn", ""),
                    "region": "us-east-1",
                    "summary": f"{engine} — {iclass}, {status.lower()}",
                    "details": {
                        "engine": engine,
                        "engine_version": i.get("EngineVersion", ""),
                        "instance_class": iclass,
                        "status": status,
                        "storage_gb": i.get("AllocatedStorage", 0),
                        "multi_az": i.get("MultiAZ", False),
                        "endpoint": i.get("Endpoint", {}).get("Address", ""),
                    },
                })
        except ClientError:
            logger.warning("RDS describe_db_instances failed", exc_info=True)
        return resources

    # ── OpenSearch Domains ─────────────────────────────────────────────

    def _scan_opensearch(self) -> list[dict]:
        os_client = self._client("opensearch")
        resources = []
        try:
            resp = os_client.list_domain_names()
            for d in resp.get("DomainNames", []):
                name = d.get("DomainName", "")
                engine = d.get("EngineType", "OpenSearch")
                resources.append({
                    "resource_type": "opensearch_domain",
                    "category": "Database",
                    "subcategory": "OpenSearch",
                    "name": name,
                    "arn": f"arn:aws:es:us-east-1::domain/{name}",
                    "region": "us-east-1",
                    "summary": f"{engine} domain",
                    "details": {"engine_type": engine},
                })
        except ClientError:
            logger.warning("OpenSearch list_domain_names failed", exc_info=True)
        return resources

    # ── Detail fetch ───────────────────────────────────────────────────

    async def _get_detail(self, resource_type: str, resource_id: str) -> dict | None:
        """Fetch rich detail for a single resource."""
        import asyncio
        loop = asyncio.get_running_loop()

        if resource_type == "knowledge_base":
            return await loop.run_in_executor(None, self._detail_kb, resource_id)
        if resource_type == "bedrock_agent":
            return await loop.run_in_executor(None, self._detail_agent, resource_id)
        return None

    def _detail_kb(self, kb_id: str) -> dict:
        agent = self._client("bedrock-agent")
        resp = agent.get_knowledge_base(knowledgeBaseId=kb_id)
        kb = resp.get("knowledgeBase", {})
        # Get data sources
        ds_resp = agent.list_data_sources(knowledgeBaseId=kb_id, maxResults=10)
        sources = [
            {"name": ds.get("name", ""), "status": ds.get("status", ""), "type": ds.get("dataSourceConfiguration", {}).get("type", "")}
            for ds in ds_resp.get("dataSourceSummaries", [])
        ]
        return {
            "kb_id": kb_id,
            "name": kb.get("name", ""),
            "description": kb.get("description", ""),
            "status": kb.get("status", ""),
            "storage_type": kb.get("storageConfiguration", {}).get("type", "Unknown"),
            "embedding_model": kb.get("knowledgeBaseConfiguration", {}).get("vectorKnowledgeBaseConfiguration", {}).get("embeddingModelArn", "").split("/")[-1],
            "data_sources": sources,
            "created_at": kb.get("createdAt", ""),
            "updated_at": kb.get("updatedAt", ""),
        }

    def _detail_agent(self, agent_id: str) -> dict:
        agent = self._client("bedrock-agent")
        resp = agent.get_agent(agentId=agent_id)
        a = resp.get("agent", {})
        return {
            "agent_id": agent_id,
            "name": a.get("agentName", ""),
            "description": a.get("description", ""),
            "status": a.get("agentStatus", ""),
            "model_id": a.get("foundationModel", ""),
            "instruction": (a.get("instruction", "") or "")[:200],
            "idle_timeout": a.get("idleSessionTTLInSeconds", 0),
            "created_at": a.get("createdAt", ""),
            "updated_at": a.get("updatedAt", ""),
        }
