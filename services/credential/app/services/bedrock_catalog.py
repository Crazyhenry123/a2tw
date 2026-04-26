"""Bedrock model catalog — live API + static fallback."""

import logging
from typing import Any

from a2tw_common.clients.aws.bedrock_models import BedrockModelsClient

logger = logging.getLogger(__name__)

# Static fallback catalog (used when Bedrock API is unavailable)
BEDROCK_MODELS_STATIC = [
    {"model_id": "anthropic.claude-opus-4-6-v1", "model_name": "Claude Opus 4.6", "provider": "Anthropic",
     "input_price_per_1k": 0.015, "output_price_per_1k": 0.075, "max_tokens": 200000,
     "supports_tools": True, "supports_vision": True, "supports_streaming": True},
    {"model_id": "anthropic.claude-sonnet-4-6-v1", "model_name": "Claude Sonnet 4.6", "provider": "Anthropic",
     "input_price_per_1k": 0.003, "output_price_per_1k": 0.015, "max_tokens": 200000,
     "supports_tools": True, "supports_vision": True, "supports_streaming": True},
    {"model_id": "anthropic.claude-haiku-4-5-20251001", "model_name": "Claude Haiku 4.5", "provider": "Anthropic",
     "input_price_per_1k": 0.0008, "output_price_per_1k": 0.004, "max_tokens": 200000,
     "supports_tools": True, "supports_vision": True, "supports_streaming": True},
]


class BedrockCatalog:
    """Model catalog with live Bedrock API and static fallback.

    When live mode is enabled, calls bedrock.list_foundation_models().
    Falls back to static list on API failure.
    """

    def __init__(
        self,
        region: str = "us-east-1",
        endpoint_url: str | None = None,
        live: bool = True,
    ):
        self._live = live
        self._client: BedrockModelsClient | None = None
        if live:
            try:
                self._client = BedrockModelsClient(
                    region=region,
                    endpoint_url=endpoint_url,
                )
            except Exception:
                logger.warning("Failed to create BedrockModelsClient; using static catalog", exc_info=True)

    # ── Sync methods (backward-compatible) ─────────────────────────────

    def get_models(self) -> list[dict]:
        """Synchronous fallback for existing callers."""
        return BEDROCK_MODELS_STATIC

    def get_model(self, model_id: str) -> dict | None:
        for m in BEDROCK_MODELS_STATIC:
            if m["model_id"] == model_id:
                return m
        return None

    def get_capabilities(self, model_id: str) -> dict | None:
        m = self.get_model(model_id)
        if not m:
            return None
        return {
            "model_id": m["model_id"], "supports_tools": m["supports_tools"],
            "supports_vision": m["supports_vision"], "max_tokens": m["max_tokens"],
            "supports_streaming": m["supports_streaming"],
        }

    # ── Async methods (live Bedrock API) ───────────────────────────────

    async def list_models_live(self, provider: str | None = None) -> list[dict[str, Any]]:
        """Fetch models from Bedrock API. Falls back to static on failure."""
        if not self._client:
            return BEDROCK_MODELS_STATIC

        try:
            models = await self._client.list_models(provider=provider)
            return [m.to_dict() for m in models]
        except Exception:
            logger.warning("Bedrock list_foundation_models failed; returning static catalog", exc_info=True)
            return BEDROCK_MODELS_STATIC

    async def get_model_live(self, model_id: str) -> dict | None:
        """Fetch single model detail from Bedrock API."""
        if not self._client:
            return self.get_model(model_id)

        try:
            resp = await self._client.get_model(model_id)
            detail = resp.get("modelDetails", {})
            return {
                "model_id": detail.get("modelId", model_id),
                "model_name": detail.get("modelName", ""),
                "provider": detail.get("providerName", ""),
                "input_modalities": detail.get("inputModalities", []),
                "output_modalities": detail.get("outputModalities", []),
                "supports_streaming": detail.get("responseStreamingSupported", False),
                "status": detail.get("modelLifecycle", {}).get("status", "UNKNOWN"),
            }
        except Exception:
            logger.warning("Bedrock get_foundation_model failed for %s", model_id, exc_info=True)
            return self.get_model(model_id)
