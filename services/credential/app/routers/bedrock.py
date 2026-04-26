"""Bedrock model catalog routes — live API + static fallback."""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.config import settings
from app.dependencies import get_current_user
from app.services.bedrock_catalog import BedrockCatalog

router = APIRouter(prefix="/resources", tags=["bedrock"])

catalog = BedrockCatalog(
    region=settings.bedrock_region,
    endpoint_url=settings.bedrock_endpoint_url or None,
    live=settings.bedrock_catalog_live,
)


@router.get("/bedrock-models")
async def list_models(
    provider: str | None = Query(None, description="Filter by provider (e.g. 'Anthropic')"),
    live: bool = Query(True, description="Use live Bedrock API (False = static fallback)"),
    user: dict = Depends(get_current_user),
):
    if live:
        models = await catalog.list_models_live(provider=provider)
    else:
        models = catalog.get_models()
    return {"models": models}


@router.get("/bedrock-models/{model_id}")
async def get_model(
    model_id: str,
    live: bool = Query(True),
    user: dict = Depends(get_current_user),
):
    if live:
        model = await catalog.get_model_live(model_id)
    else:
        model = catalog.get_model(model_id)
    if not model:
        raise HTTPException(status_code=404, detail="Model not found")
    return model


@router.get("/bedrock-models/{model_id}/capabilities")
async def get_capabilities(
    model_id: str,
    user: dict = Depends(get_current_user),
):
    caps = catalog.get_capabilities(model_id)
    if not caps:
        raise HTTPException(status_code=404, detail="Model not found")
    return caps
