"""Audit event schemas."""
from datetime import datetime
from pydantic import BaseModel

class AuditEventResponse(BaseModel):
    id: str
    actor_id: str
    action: str
    resource_type: str
    resource_id: str
    timestamp: datetime
    details: dict
