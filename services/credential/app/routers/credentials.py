"""Credential CRUD routes."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_session
from app.schemas.credentials import CredentialCreate, CredentialResponse, CredentialListResponse
from app.services.credential_service import CredentialService

router = APIRouter(prefix="/credentials", tags=["credentials"])


@router.post("", status_code=201, response_model=CredentialResponse)
async def store_credential(
    body: CredentialCreate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = CredentialService(session)
    return await svc.store_credential(
        user["id"], body.name, body.provider,
        body.access_key_id, body.secret_access_key, body.region,
    )


@router.get("", response_model=CredentialListResponse)
async def list_credentials(
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = CredentialService(session)
    items = await svc.list_credentials(user["id"])
    return CredentialListResponse(items=items, total=len(items))


@router.get("/{credential_id}", response_model=CredentialResponse)
async def get_credential(
    credential_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = CredentialService(session)
    cred = await svc.get_credential(user["id"], credential_id)
    if not cred:
        raise HTTPException(status_code=404, detail="Credential not found")
    return cred


@router.delete("/{credential_id}", status_code=204)
async def delete_credential(
    credential_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = CredentialService(session)
    if not await svc.delete_credential(user["id"], credential_id):
        raise HTTPException(status_code=404, detail="Credential not found")


@router.post("/{credential_id}/validate")
async def validate_credential(
    credential_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = CredentialService(session)
    return await svc.validate_credential(credential_id)
