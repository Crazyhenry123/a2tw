"""Auth request/response schemas."""

from pydantic import BaseModel


class DevLoginRequest(BaseModel):
    email: str
    display_name: str = ""
    department: str = "General"
    job_title: str = ""


class DevLoginResponse(BaseModel):
    user_id: str
    email: str
    display_name: str
    department: str
    job_title: str
    role: str
    role_level: int
    message: str = "Login successful"
