"""Import every model so Alembic can discover the full metadata."""

from __future__ import annotations

from .auth_throttle import AuthThrottle
from .auth_token import (
    AUTH_TOKEN_PURPOSES,
    EMAIL_VERIFICATION_PURPOSE,
    PASSWORD_RESET_PURPOSE,
    AuthToken,
)
from .connection import NgoConnection
from .donation import Donation
from .ngo import Ngo
from .request import FoodRequest
from .user import (
    DEFAULT_USER_ROLE,
    SELF_REGISTER_ROLES,
    USER_ROLES,
    User,
)
from .volunteer import Volunteer

__all__ = [
    "AUTH_TOKEN_PURPOSES",
    "AuthThrottle",
    "AuthToken",
    "DEFAULT_USER_ROLE",
    "Donation",
    "EMAIL_VERIFICATION_PURPOSE",
    "FoodRequest",
    "Ngo",
    "NgoConnection",
    "PASSWORD_RESET_PURPOSE",
    "SELF_REGISTER_ROLES",
    "USER_ROLES",
    "User",
    "Volunteer",
]
