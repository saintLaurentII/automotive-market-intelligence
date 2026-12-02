# api/__init__.py
"""
FastAPI API module.
"""
from .router import api_router
from .dependencies import (
    get_current_user,
    get_current_user_id,
    get_admin_user,
    # get_premium_user,
)

__all__ = [
    "api_router",
    "get_current_user",
    "get_current_user_id",
    "get_admin_user",
    # "get_premium_user",
]
