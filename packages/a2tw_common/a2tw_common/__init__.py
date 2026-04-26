"""Agent2TheWorld shared service infrastructure."""

from .config import BaseServiceConfig
from .dependencies import get_current_user, get_redis, get_session, require_admin
from .errors import AppError, register_error_handlers
from .health import router as health_router
from .schemas import ErrorResponse, PaginatedResponse, SuccessResponse

__all__ = [
    "AppError",
    "BaseServiceConfig",
    "ErrorResponse",
    "PaginatedResponse",
    "SuccessResponse",
    "get_current_user",
    "get_redis",
    "get_session",
    "health_router",
    "register_error_handlers",
    "require_admin",
]
