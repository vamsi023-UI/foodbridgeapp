"""Volunteer model."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .base import TimestampMixin

if TYPE_CHECKING:
    from .user import User


class Volunteer(TimestampMixin, db.Model):
    """A community volunteer who supports pickups and deliveries."""

    __tablename__ = "volunteers"
    __table_args__ = (
        CheckConstraint(
            "deliveries >= 0", name="ck_volunteers_deliveries_nonnegative"
        ),
        Index("ix_volunteers_active", "active"),
        {
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_unicode_ci",
        },
    )

    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    area: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[str] = mapped_column(String(80), nullable=False)
    availability: Mapped[str] = mapped_column(String(40), nullable=False)
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    deliveries: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    joined_at: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )

    user: Mapped[Optional["User"]] = relationship(back_populates="volunteer")

    def __repr__(self) -> str:
        return f"<Volunteer {self.id} {self.name}>"
