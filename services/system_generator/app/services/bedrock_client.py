"""Bedrock model provider for the Expert Agent via Strands SDK."""

import logging
from strands.models import BedrockModel

from app.config import settings

logger = logging.getLogger(__name__)


def create_model(model_id: str | None = None, region: str | None = None) -> BedrockModel:
    """Create a Strands BedrockModel for the given model ID and region."""
    mid = model_id or settings.default_model_id
    reg = region or settings.bedrock_region
    logger.info("Creating BedrockModel: model=%s region=%s", mid, reg)
    return BedrockModel(model_id=mid, region_name=reg)
