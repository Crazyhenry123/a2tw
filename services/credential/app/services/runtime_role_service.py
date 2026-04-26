"""Runtime-role registration and scoped-template creation.

Two flows:
  * register_existing — user attests they own an IAM role that trusts
    bedrock-agentcore. We validate the trust policy via GetRole before
    persisting.
  * create_scoped_template — platform creates a workspace-scoped role
    via IAM CreateRole + inline policies with workspace_id hardcoded
    (simpler than session-tag gating for BYO setups).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings

logger = logging.getLogger(__name__)

_ARN_RE = re.compile(r"^arn:aws:iam::(\d{12}):role/([A-Za-z0-9+=,.@_/-]+)$")
_AGENTCORE_SERVICE = "bedrock-agentcore.amazonaws.com"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_dict(row) -> dict:
    return {
        "id": str(row["id"]),
        "user_id": str(row["user_id"]),
        "workspace_id": str(row["workspace_id"]),
        "arn": row["arn"],
        "name": row["name"],
        "source": row["source"],
        "description": row.get("description"),
        "created_at": row["created_at"].isoformat() if row["created_at"] else _now_iso(),
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else _now_iso(),
    }


class InvalidRoleArn(Exception):
    pass


class TrustPolicyRejected(Exception):
    pass


class RuntimeRoleService:
    def __init__(self, session: AsyncSession):
        self.session = session

    # ── Listing ────────────────────────────────────────────────────────
    async def list_by_workspace(
        self, workspace_id: str, user_id: str | None = None,
    ) -> list[dict]:
        # Visibility rule: the workspace owner sees roles registered against
        # their workspace. A tighter ACL (admin override) can be added later.
        params = {"wid": workspace_id}
        where = "workspace_id = :wid"
        if user_id is not None:
            params["uid"] = user_id
            where += " AND user_id = :uid"
        result = await self.session.execute(
            text(
                "SELECT id, user_id, workspace_id, arn, name, source, description,"
                " created_at, updated_at"
                f" FROM credentials.runtime_roles WHERE {where}"
                " ORDER BY created_at DESC"
            ),
            params,
        )
        return [_row_to_dict(r) for r in result.mappings()]

    # ── BYO register ───────────────────────────────────────────────────
    async def register_existing(
        self,
        user_id: str,
        workspace_id: str,
        arn: str,
        name: str,
        description: str | None = None,
        *,
        validate_trust: bool = True,
    ) -> dict:
        arn = arn.strip()
        if not _ARN_RE.match(arn):
            raise InvalidRoleArn(
                f"'{arn}' is not a valid IAM role ARN "
                "(expected arn:aws:iam::<acct>:role/<name>)"
            )

        if validate_trust:
            role_name = _ARN_RE.match(arn).group(2)
            ok = await self._trust_policy_permits_agentcore(role_name)
            if not ok:
                raise TrustPolicyRejected(
                    f"Role {role_name} does not trust {_AGENTCORE_SERVICE}. "
                    f"Add it to the role's assume-role policy and retry."
                )

        return await self._persist(user_id, workspace_id, arn, name, "byo", description)

    # ── Scoped-template create ─────────────────────────────────────────
    async def create_scoped_template(
        self,
        user_id: str,
        workspace_id: str,
        name: str,
        *,
        allow_bedrock_invoke: bool = True,
        allow_kb_retrieve: bool = True,
        allow_s3_workspace_data: bool = True,
        allow_dynamodb_memory: bool = True,
        allow_secrets_workspace: bool = True,
    ) -> dict:
        """Create a workspace-scoped IAM role in the same AWS account.

        Names the role `a2tw-<env>-ws-<short>-<name>` so it stays inside the
        existing PassRole `a2tw-*` guardrail. Inline policies hardcode
        `workspace_id` into resource ARNs for strict isolation (no session
        tags needed for BYO setups).
        """
        env_name = settings.environment if settings.environment != "local" else "dev"
        short = workspace_id.replace("-", "")[:12]
        # IAM role names: max 64 chars
        role_name = f"a2tw-{env_name}-ws-{short}-{re.sub(r'[^A-Za-z0-9_-]', '', name)}"[:64]

        iam = boto3.client("iam")
        sts = boto3.client("sts")

        loop = asyncio.get_running_loop()
        account_id = (await loop.run_in_executor(None, sts.get_caller_identity))["Account"]

        trust_doc = {
            "Version": "2012-10-17",
            "Statement": [{
                "Effect": "Allow",
                "Principal": {"Service": _AGENTCORE_SERVICE},
                "Action": ["sts:AssumeRole", "sts:TagSession"],
                "Condition": {
                    "StringEquals": {"sts:ExternalId": workspace_id},
                },
            }],
        }

        try:
            resp = await loop.run_in_executor(
                None,
                lambda: iam.create_role(
                    RoleName=role_name,
                    AssumeRolePolicyDocument=json.dumps(trust_doc),
                    Description=f"A2TW workspace-scoped runtime role for {workspace_id}",
                    Tags=[
                        {"Key": "workspace_id", "Value": workspace_id},
                        {"Key": "a2tw:managed", "Value": "true"},
                        {"Key": "a2tw:source", "Value": "scoped_template"},
                    ],
                ),
            )
            arn = resp["Role"]["Arn"]
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code", "")
            if code == "EntityAlreadyExists":
                # Idempotent: look up existing and continue
                resp = await loop.run_in_executor(
                    None, lambda: iam.get_role(RoleName=role_name),
                )
                arn = resp["Role"]["Arn"]
            else:
                raise

        # Attach the scoped inline policy
        policy_doc = self._build_scoped_policy(
            workspace_id=workspace_id,
            env_name=env_name,
            account_id=account_id,
            allow_bedrock_invoke=allow_bedrock_invoke,
            allow_kb_retrieve=allow_kb_retrieve,
            allow_s3_workspace_data=allow_s3_workspace_data,
            allow_dynamodb_memory=allow_dynamodb_memory,
            allow_secrets_workspace=allow_secrets_workspace,
        )
        await loop.run_in_executor(
            None,
            lambda: iam.put_role_policy(
                RoleName=role_name,
                PolicyName="A2TWWorkspaceScopedPolicy",
                PolicyDocument=json.dumps(policy_doc),
            ),
        )

        return await self._persist(
            user_id, workspace_id, arn, name, "scoped_template",
            description=f"Platform-created workspace-scoped role ({role_name})",
        )

    @staticmethod
    def _build_scoped_policy(
        *,
        workspace_id: str,
        env_name: str,
        account_id: str,
        allow_bedrock_invoke: bool,
        allow_kb_retrieve: bool,
        allow_s3_workspace_data: bool,
        allow_dynamodb_memory: bool,
        allow_secrets_workspace: bool,
    ) -> dict:
        statements: list[dict] = [
            # Logs: always.
            {
                "Effect": "Allow",
                "Action": [
                    "logs:CreateLogStream",
                    "logs:PutLogEvents",
                ],
                "Resource": f"arn:aws:logs:*:{account_id}:log-group:/aws/bedrock-agentcore/*",
            },
        ]
        if allow_bedrock_invoke:
            statements.append({
                "Effect": "Allow",
                "Action": [
                    "bedrock:InvokeModel",
                    "bedrock:InvokeModelWithResponseStream",
                    "bedrock:ApplyGuardrail",
                ],
                "Resource": "*",
            })
        if allow_kb_retrieve:
            statements.append({
                "Effect": "Allow",
                "Action": ["bedrock:Retrieve", "bedrock:RetrieveAndGenerate"],
                "Resource": f"arn:aws:bedrock:*:{account_id}:knowledge-base/*",
                "Condition": {
                    "StringEquals": {
                        "aws:ResourceTag/workspace_id": workspace_id,
                    },
                },
            })
        if allow_s3_workspace_data:
            statements.append({
                "Effect": "Allow",
                "Action": [
                    "s3:GetObject", "s3:PutObject", "s3:DeleteObject",
                    "s3:ListBucket", "s3:AbortMultipartUpload",
                ],
                "Resource": [
                    f"arn:aws:s3:::a2tw-{env_name}-data-{account_id}",
                    f"arn:aws:s3:::a2tw-{env_name}-data-{account_id}/workspaces/{workspace_id}/*",
                ],
            })
        if allow_dynamodb_memory:
            statements.append({
                "Effect": "Allow",
                "Action": [
                    "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem",
                    "dynamodb:DeleteItem", "dynamodb:Query",
                    "dynamodb:BatchGetItem", "dynamodb:BatchWriteItem",
                ],
                "Resource": [
                    f"arn:aws:dynamodb:*:{account_id}:table/a2tw-{env_name}-agent-memory",
                    f"arn:aws:dynamodb:*:{account_id}:table/a2tw-{env_name}-agent-memory/index/*",
                ],
                "Condition": {
                    "ForAllValues:StringEquals": {
                        "dynamodb:LeadingKeys": [workspace_id],
                    },
                },
            })
        if allow_secrets_workspace:
            statements.append({
                "Effect": "Allow",
                "Action": ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"],
                "Resource": f"arn:aws:secretsmanager:*:{account_id}:secret:a2tw/{env_name}/ws/{workspace_id}/*",
            })
        return {"Version": "2012-10-17", "Statement": statements}

    # ── Delete ─────────────────────────────────────────────────────────
    async def delete(self, user_id: str, role_id: str) -> bool:
        result = await self.session.execute(
            text(
                "DELETE FROM credentials.runtime_roles"
                " WHERE id = :id AND user_id = :uid RETURNING id, arn, source"
            ),
            {"id": role_id, "uid": user_id},
        )
        row = result.mappings().first()
        await self.session.commit()
        if not row:
            return False
        # For scoped_template we also clean up the IAM role (best-effort).
        if row["source"] == "scoped_template":
            try:
                iam = boto3.client("iam")
                role_name = _ARN_RE.match(row["arn"]).group(2)
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(
                    None,
                    lambda: iam.delete_role_policy(
                        RoleName=role_name, PolicyName="A2TWWorkspaceScopedPolicy",
                    ),
                )
                await loop.run_in_executor(
                    None, lambda: iam.delete_role(RoleName=role_name),
                )
            except Exception as e:
                logger.warning("IAM cleanup for %s failed (non-fatal): %s", row["arn"], e)
        return True

    # ── Internal helpers ───────────────────────────────────────────────
    async def _persist(
        self,
        user_id: str,
        workspace_id: str,
        arn: str,
        name: str,
        source: str,
        description: str | None,
    ) -> dict:
        result = await self.session.execute(
            text(
                "INSERT INTO credentials.runtime_roles"
                " (id, user_id, workspace_id, arn, name, source, description)"
                " VALUES (:id, :uid, :wid, :arn, :name, :src, :desc)"
                " ON CONFLICT (workspace_id, arn) DO UPDATE SET"
                "  name = EXCLUDED.name,"
                "  description = EXCLUDED.description,"
                "  updated_at = NOW()"
                " RETURNING id, user_id, workspace_id, arn, name, source, description,"
                "  created_at, updated_at"
            ),
            {
                "id": str(uuid.uuid4()), "uid": user_id, "wid": workspace_id,
                "arn": arn, "name": name, "src": source, "desc": description,
            },
        )
        await self.session.commit()
        row = result.mappings().first()
        return _row_to_dict(row)

    async def _trust_policy_permits_agentcore(self, role_name: str) -> bool:
        """GetRole + inspect AssumeRolePolicyDocument."""
        try:
            iam = boto3.client("iam")
            loop = asyncio.get_running_loop()
            resp = await loop.run_in_executor(
                None, lambda: iam.get_role(RoleName=role_name),
            )
        except ClientError as e:
            logger.warning("GetRole(%s) failed: %s", role_name, e)
            return False
        doc = resp["Role"].get("AssumeRolePolicyDocument") or {}
        # boto3 returns it as a dict already when using Python dict; double-check
        if isinstance(doc, str):
            try:
                doc = json.loads(doc)
            except Exception:
                return False
        for stmt in doc.get("Statement", []) or []:
            if stmt.get("Effect") != "Allow":
                continue
            principal = stmt.get("Principal") or {}
            services = principal.get("Service")
            if isinstance(services, str):
                services = [services]
            services = [s for s in (services or [])]
            if _AGENTCORE_SERVICE in services:
                return True
        return False
