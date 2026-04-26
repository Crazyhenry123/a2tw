"""Client for Amazon Bedrock model catalog (list_foundation_models)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from a2tw_common.clients.aws._base import AWSClientBase

logger = logging.getLogger(__name__)


@dataclass
class FoundationModel:
    """Parsed Bedrock foundation model metadata."""

    model_id: str
    model_name: str
    provider: str
    input_modalities: list[str]
    output_modalities: list[str]
    supports_streaming: bool
    supports_inference: bool
    model_lifecycle_status: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "model_name": self.model_name,
            "provider": self.provider,
            "input_modalities": self.input_modalities,
            "output_modalities": self.output_modalities,
            "supports_streaming": self.supports_streaming,
            "supports_inference": self.supports_inference,
            "status": self.model_lifecycle_status,
        }


class BedrockModelsClient:
    """List and inspect foundation models available in Bedrock.

    Usage::

        client = BedrockModelsClient(region="us-east-1")
        models = await client.list_models(provider="Anthropic")
        for m in models:
            print(f"{m.model_id}: {m.model_name}")
    """

    def __init__(self, region: str = "us-east-1", endpoint_url: str | None = None) -> None:
        self._client = AWSClientBase("bedrock", region=region, endpoint_url=endpoint_url)

    async def list_models(
        self,
        provider: str | None = None,
        output_modality: str | None = None,
        inference_type: str | None = None,
    ) -> list[FoundationModel]:
        """List foundation models, optionally filtered."""
        kwargs: dict[str, Any] = {}
        if provider:
            kwargs["byProvider"] = provider
        if output_modality:
            kwargs["byOutputModality"] = output_modality
        if inference_type:
            kwargs["byInferenceType"] = inference_type

        resp = await self._client._call("list_foundation_models", **kwargs)
        models = []
        for m in resp.get("modelSummaries", []):
            models.append(FoundationModel(
                model_id=m.get("modelId", ""),
                model_name=m.get("modelName", ""),
                provider=m.get("providerName", ""),
                input_modalities=m.get("inputModalities", []),
                output_modalities=m.get("outputModalities", []),
                supports_streaming=m.get("responseStreamingSupported", False),
                supports_inference="ON_DEMAND" in m.get("inferenceTypesSupported", []),
                model_lifecycle_status=m.get("modelLifecycle", {}).get("status", "UNKNOWN"),
            ))
        return models

    async def get_model(self, model_id: str) -> dict:
        """Get detailed info for a single model."""
        return await self._client._call("get_foundation_model", modelIdentifier=model_id)

    def close(self) -> None:
        self._client.close()
