"""User account model and role constants."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Optional

from flask_login import UserMixin
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from .base import TimestampMixin, utcnow

if TYPE_CHECKING:
    from .auth_token import AuthToken
    from .donation import Donation
    from .ngo import Ngo
    from .volunteer import Volunteer

USER_ROLES: tuple[str, ...] = ("donor", "ngo", "volunteer", "admin")
SELF_REGISTER_ROLES: tuple[str, ...] = ("donor", "ngo", "volunteer")
DEFAULT_USER_ROLE = "donor"

USER_ROLE_CHECK = (
    "role IN ('donor', 'ngo', 'volunteer', 'admin')"
)


class User(TimestampMixin, UserMixin, db.Model):
    """A FoodBridge account.

    Passwords are stored only as Werkzeug scrypt hashes. The public
    serialization helper deliberately omits the password hash.
    """

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        CheckConstraint(USER_ROLE_CHECK, name="ck_users_role"),
        {
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_unicode_ci",
        },
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(
        String(20), nullable=False, default=DEFAULT_USER_ROLE
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    last_login_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )
    email_verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )
    # Incrementing this value invalidates every existing signed session for
    # the account. Password resets bump it so stolen sessions cannot survive.
    auth_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )

    donations: Mapped[list["Donation"]] = relationship(
        back_populates="created_by",
        passive_deletes=True,
    )
    auth_tokens: Mapped[list["AuthToken"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    ngo: Mapped[Optional["Ngo"]] = relationship(
        back_populates="user",
        uselist=False,
        passive_deletes=True,
    )
    volunteer: Mapped[Optional["Volunteer"]] = relationship(
        back_populates="user",
        uselist=False,
        passive_deletes=True,
    )

    def set_password(self, password: str) -> None:
        """Hash and store a password using Werkzeug's scrypt method."""

        self.password_hash = generate_password_hash(
            password, method="scrypt"
        )

    def check_password(self, password: str) -> bool:
        """Return whether a plaintext password matches the stored hash."""

        return check_password_hash(self.password_hash, password)

    @property
    def email_verified(self) -> bool:
        """Return whether the account has proved control of its email."""

        return self.email_verified_at is not None

    def mark_email_verified(self) -> None:
        """Record successful email verification without moving the clock."""

        if self.email_verified_at is None:
            self.email_verified_at = utcnow()

    def to_public_dict(self) -> dict:
        """Return safe account fields for API responses."""

        return {
            "id": self.id,
            "email": self.email,
            "full_name": self.full_name,
            "role": self.role,
            "is_active": self.is_active,
            "email_verified": self.email_verified,
            "created_at": (
                self.created_at.isoformat() if self.created_at else None
            ),
            "last_login_at": (
                self.last_login_at.isoformat() if self.last_login_at else None
            ),
        }

    def __repr__(self) -> str:
        return f"<User {self.id}>"
