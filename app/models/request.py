"""NGO food-request model."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .base import TimestampMixin
from .enums import REQUEST_STATUS_CHECK

if TYPE_CHECKING:
    from .donation import Donation
    from .ngo import Ngo


class FoodRequest(TimestampMixin, db.Model):
    """An NGO's request for a specific donation."""

    __tablename__ = "food_requests"
    __table_args__ = (
        CheckConstraint(
            REQUEST_STATUS_CHECK, name="ck_food_requests_status"
        ),
        Index(
            "ix_food_requests_status_created_at", "status", "created_at"
        ),
        Index("ix_food_requests_donation_id", "donation_id"),
        Index("ix_food_requests_ngo_id", "ngo_id"),
        {
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_unicode_ci",
        },
    )

    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    donation_id: Mapped[str] = mapped_column(
        String(20),
        ForeignKey("donations.id", ondelete="CASCADE"),
        nullable=False,
    )
    ngo_id: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("ngos.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="Pending"
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    donation: Mapped["Donation"] = relationship(back_populates="requests")
    ngo: Mapped["Ngo"] = relationship(back_populates="requests")

    def __repr__(self) -> str:
        return f"<FoodRequest {self.id} {self.status}>"
