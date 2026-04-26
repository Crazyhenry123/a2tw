"""Generation session schemas."""
from datetime import datetime
from pydantic import BaseModel

class SessionCreate(BaseModel):
    workspace_id: str
    initial_message: str = ""

class MessageRequest(BaseModel):
    content: str

class SessionResponse(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    status: str
    messages: list
    proposal_id: str | None = None
    created_at: datetime
