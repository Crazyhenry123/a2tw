"""Runtime-role management routes.

IAM role ARNs used by deployed AI systems at runtime. Separate from the
credentials router (which handles AWS access keys for the control plane).
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_session
from app.schemas.runtime_roles import (
    RuntimeRoleListResponse,
    RuntimeRoleRegister,
    RuntimeRoleResponse,
    RuntimeRoleScopedTemplateCreate,
)
from app.services.runtime_role_service import (
    InvalidRoleArn,
    RuntimeRoleService,
    TrustPolicyRejected,
)

router = APIRouter(prefix="/credentials/roles", tags=["runtime-roles"])


@router.get("", response_model=RuntimeRoleListResponse)
async def list_runtime_roles(
    workspace_id: str = Query(..., description="Workspace to list roles for"),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = RuntimeRoleService(session)
    # Admins (role_level <= 1) see all roles in the workspace; regular users
    # only see their own registrations.
    items = await svc.list_by_workspace(
        workspace_id,
        user_id=None if user.get("role_level", 99) <= 1 else user["id"],
    )
    return RuntimeRoleListResponse(items=items, total=len(items))


@router.post("", status_code=201, response_model=RuntimeRoleResponse)
async def register_runtime_role(
    body: RuntimeRoleRegister,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Register an existing IAM role ARN for use as an agent runtime role.

    Validates the role's trust policy includes ``bedrock-agentcore.amazonaws.com``
    before persisting.
    """
    svc = RuntimeRoleService(session)
    try:
        return await svc.register_existing(
            user_id=user["id"],
            workspace_id=body.workspace_id,
            arn=body.arn,
            name=body.name,
            description=body.description,
        )
    except InvalidRoleArn as e:
        raise HTTPException(status_code=400, detail=str(e))
    except TrustPolicyRejected as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/scoped-template", status_code=201, response_model=RuntimeRoleResponse)
async def create_scoped_template_role(
    body: RuntimeRoleScopedTemplateCreate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Create a workspace-scoped IAM role on the user's behalf.

    Resulting role name: ``a2tw-<env>-ws-<short>-<name>`` with inline policies
    hard-coded to the workspace_id so no session tagging is required.
    """
    svc = RuntimeRoleService(session)
    try:
        return await svc.create_scoped_template(
            user_id=user["id"],
            workspace_id=body.workspace_id,
            name=body.name,
            allow_bedrock_invoke=body.allow_bedrock_invoke,
            allow_kb_retrieve=body.allow_kb_retrieve,
            allow_s3_workspace_data=body.allow_s3_workspace_data,
            allow_dynamodb_memory=body.allow_dynamodb_memory,
            allow_secrets_workspace=body.allow_secrets_workspace,
        )
    except Exception as e:
        # Surface the AWS error message so the UI can show it.
        raise HTTPException(status_code=400, detail=f"Failed to create role: {e}")


@router.delete("/{role_id}", status_code=204)
async def delete_runtime_role(
    role_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = RuntimeRoleService(session)
    if not await svc.delete(user["id"], role_id):
        raise HTTPException(status_code=404, detail="Runtime role not found")
