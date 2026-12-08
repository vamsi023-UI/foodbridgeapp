"""NGO connection model."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db
from .base import utcnow

if TYPE_CHECKING:
    from .ngo import Ngo


class NgoConnection(db.Model):
    """A saved connection between the community and an NGO."""

    __tablename__ = "ngo_connections"
    __table_args__ = (
        UniqueConstraint("ngo_id", name="uq_ngo_connections_ngo_id"),
        {
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_unicode_ci",
        },
    )

    id: Mapped[int] = mapped_column(
        primary_key=True, autoincrement=True
    )
    ngo_id: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("ngos.id", ondelete="CASCADE"),
        nullable=False,
    )
    connected_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )

    ngo: Mapped["Ngo"] = relationship(back_populates="connection")

    def __repr__(self) -> str:
        return f"<NgoConnection {self.ngo_id}>"
