"""Resource discovery schemas."""
from pydantic import BaseModel

class ResourceScanResponse(BaseModel):
    scan_id: str
    status: str
    message: str

class DiscoveredResource(BaseModel):
    resource_type: str
    name: str
    arn: str
    region: str
    details: dict = {}

class ResourceListResponse(BaseModel):
    resources: list[DiscoveredResource]
    scan_id: str | None = None
    scanned_at: str | None = None
