"""Credential schemas."""
from pydantic import BaseModel

class CredentialCreate(BaseModel):
    name: str
    provider: str = "aws"
    access_key_id: str
    secret_access_key: str
    region: str = "us-east-1"

class CredentialResponse(BaseModel):
    id: str
    user_id: str
    name: str
    provider: str
    masked_key: str
    region: str
    status: str
    created_at: str
    updated_at: str

class CredentialListResponse(BaseModel):
    items: list[CredentialResponse]
    total: int
