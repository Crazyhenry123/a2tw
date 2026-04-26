"""Bedrock model schemas."""
from pydantic import BaseModel

class BedrockModel(BaseModel):
    model_id: str
    model_name: str
    provider: str
    input_price_per_1k: float
    output_price_per_1k: float
    max_tokens: int
    supports_tools: bool
    supports_vision: bool
    supports_streaming: bool

class ModelCapabilities(BaseModel):
    model_id: str
    supports_tools: bool
    supports_vision: bool
    max_tokens: int
    supports_streaming: bool
