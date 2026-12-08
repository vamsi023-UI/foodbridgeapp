"""NGO partner model."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from sqlalchemy import JSON, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .base import TimestampMixin

if TYPE_CHECKING:
    from .connection import NgoConnection
    from .donation import Donation
    from .request import FoodRequest
    from .user import User


class Ngo(TimestampMixin, db.Model):
    """A community organisation that can request and receive food."""

    __tablename__ = "ngos"
    __table_args__ = {
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_unicode_ci",
    }

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    short_name: Mapped[str] = mapped_column(String(16), nullable=False)
    area: Mapped[str] = mapped_column(String(80), nullable=False)
    focus: Mapped[str] = mapped_column(Text, nullable=False)
    needs: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    response_time: Mapped[str] = mapped_column(String(80), nullable=False)
    tone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )

    user: Mapped[Optional["User"]] = relationship(back_populates="ngo")
    donations: Mapped[list["Donation"]] = relationship(
        back_populates="ngo",
        passive_deletes=True,
    )
    requests: Mapped[list["FoodRequest"]] = relationship(
        back_populates="ngo",
        passive_deletes=True,
    )
    connection: Mapped[Optional["NgoConnection"]] = relationship(
        back_populates="ngo",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )

    def __repr__(self) -> str:
        return f"<Ngo {self.id}>"
