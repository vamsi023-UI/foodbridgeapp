"""Database-backed authentication rate-limit counters."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..extensions import db
from .base import utcnow


class AuthThrottle(db.Model):
    """A hashed counter for one authentication scope and subject.

    Subjects are HMAC-SHA256 digests of an email address or client IP so raw
    personal identifiers are not duplicated in this table.
    """

    __tablename__ = "auth_throttles"
    __table_args__ = (
        UniqueConstraint(
            "scope", "key_hash", name="uq_auth_throttles_scope_key"
        ),
        CheckConstraint(
            "attempts >= 0", name="ck_auth_throttles_attempts_nonnegative"
        ),
        Index("ix_auth_throttles_updated_at", "updated_at"),
        {
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_unicode_ci",
        },
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    scope: Mapped[str] = mapped_column(String(32), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    window_started_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )
    blocked_until: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )

    def __repr__(self) -> str:
        return f"<AuthThrottle {self.scope} attempts={self.attempts}>"
