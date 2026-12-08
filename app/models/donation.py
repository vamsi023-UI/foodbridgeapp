"""Food donation model."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .base import TimestampMixin
from .enums import DONATION_STATUS_CHECK

if TYPE_CHECKING:
    from .ngo import Ngo
    from .request import FoodRequest
    from .user import User


class Donation(TimestampMixin, db.Model):
    """A surplus-food listing available to NGO partners."""

    __tablename__ = "donations"
    __table_args__ = (
        CheckConstraint(DONATION_STATUS_CHECK, name="ck_donations_status"),
        CheckConstraint(
            "quantity >= 0", name="ck_donations_quantity_nonnegative"
        ),
        CheckConstraint(
            "image_size IS NULL OR image_size >= 0",
            name="ck_donations_image_size_nonnegative",
        ),
        UniqueConstraint("image_key", name="uq_donations_image_key"),
        Index("ix_donations_status_created_at", "status", "created_at"),
        Index("ix_donations_category", "category"),
        {
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_unicode_ci",
        },
    )

    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    food_name: Mapped[str] = mapped_column(String(160), nullable=False)
    donor_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    unit: Mapped[str] = mapped_column(String(24), nullable=False)
    prep_date: Mapped[date] = mapped_column(Date, nullable=False)
    prep_time: Mapped[time] = mapped_column(Time, nullable=False)
    expiry_time: Mapped[time] = mapped_column(Time, nullable=False)
    pickup_location: Mapped[str] = mapped_column(String(255), nullable=False)
    contact_number: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    image_key: Mapped[Optional[str]] = mapped_column(
        String(191), nullable=True
    )
    image_content_type: Mapped[Optional[str]] = mapped_column(
        String(32), nullable=True
    )
    image_size: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    image_updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="Available"
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )
    ngo_id: Mapped[Optional[str]] = mapped_column(
        String(40),
        ForeignKey("ngos.id", ondelete="RESTRICT"),
        nullable=True,
    )
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_by_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    ngo: Mapped[Optional["Ngo"]] = relationship(back_populates="donations")
    created_by: Mapped[Optional["User"]] = relationship(
        back_populates="donations"
    )
    requests: Mapped[list["FoodRequest"]] = relationship(
        back_populates="donation",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return f"<Donation {self.id} {self.status}>"
