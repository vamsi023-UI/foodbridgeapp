"""Single-use tokens for email verification and password resets."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .base import utcnow

if TYPE_CHECKING:
    from .user import User


EMAIL_VERIFICATION_PURPOSE = "email_verification"
PASSWORD_RESET_PURPOSE = "password_reset"
AUTH_TOKEN_PURPOSES: tuple[str, ...] = (
    EMAIL_VERIFICATION_PURPOSE,
    PASSWORD_RESET_PURPOSE,
)

_AUTH_TOKEN_PURPOSE_CHECK = (
    "purpose IN ('email_verification', 'password_reset')"
)


class AuthToken(db.Model):
    """A hashed, single-use account token.

    The plaintext token is only ever placed in the outgoing email. The
    database stores an HMAC-SHA256 digest, so a database disclosure does not
    expose usable verification or reset links.
    """

    __tablename__ = "auth_tokens"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_auth_tokens_token_hash"),
        CheckConstraint(
            _AUTH_TOKEN_PURPOSE_CHECK, name="ck_auth_tokens_purpose"
        ),
        Index(
            "ix_auth_tokens_user_purpose",
            "user_id",
            "purpose",
            "used_at",
        ),
        {
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_unicode_ci",
        },
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )
    requested_ip: Mapped[Optional[str]] = mapped_column(
        String(45), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )

    user: Mapped["User"] = relationship(back_populates="auth_tokens")

    def __repr__(self) -> str:
        return f"<AuthToken {self.id} purpose={self.purpose}>"
