"""Volunteer roster endpoints."""

from __future__ import annotations

from datetime import date

from flask import jsonify
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ...extensions import db
from ...models import Volunteer
from . import domain_bp
from .common import (
    ApiError,
    can_manage_volunteer,
    get_json_object,
    next_id,
    require_authenticated,
    serialize_volunteer,
    validate_volunteer_create,
    validate_volunteer_update,
)


def _volunteer_or_404(volunteer_id: str) -> Volunteer:
    volunteer = db.session.get(Volunteer, volunteer_id)
    if volunteer is None:
        raise ApiError(404, "NOT_FOUND", "Volunteer not found.")
    return volunteer


@domain_bp.get("/volunteers")
def list_volunteers():
    """Return the volunteer roster. Phone numbers are private."""

    volunteers = db.session.scalars(
        select(Volunteer).order_by(
            Volunteer.created_at.asc(), Volunteer.id.asc()
        )
    ).all()
    return jsonify(
        ok=True,
        volunteers=[
            serialize_volunteer(volunteer) for volunteer in volunteers
        ],
    )


@domain_bp.get("/volunteers/<volunteer_id>")
def get_volunteer(volunteer_id: str):
    """Return one volunteer profile with permission-aware fields."""

    volunteer = _volunteer_or_404(volunteer_id)
    return jsonify(ok=True, volunteer=serialize_volunteer(volunteer))


@domain_bp.post("/volunteers")
def create_volunteer():
    """Register a volunteer profile owned by the signed-in account."""

    user = require_authenticated()
    data = validate_volunteer_create(get_json_object())

    existing = db.session.scalar(
        select(Volunteer.id).where(Volunteer.user_id == user.id)
    )
    if existing is not None:
        raise ApiError(
            409,
            "VOLUNTEER_PROFILE_EXISTS",
            "This account already has a volunteer profile.",
        )

    volunteer = Volunteer(
        id=next_id(Volunteer, Volunteer.id, "VOL", 107),
        name=data["name"],
        phone=data["phone"],
        area=data["area"],
        role=data["role"],
        availability=data["availability"],
        active=True,
        deliveries=0,
        joined_at=date.today(),
        user_id=None if user.role == "admin" else user.id,
    )
    db.session.add(volunteer)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ApiError(
            409,
            "CONFLICT",
            "The volunteer profile could not be created. Please try again.",
        ) from error

    return jsonify(
        ok=True, volunteer=serialize_volunteer(volunteer)
    ), 201


@domain_bp.patch("/volunteers/<volunteer_id>")
def update_volunteer(volunteer_id: str):
    """Pause or reactivate a volunteer profile."""

    require_authenticated()
    volunteer = _volunteer_or_404(volunteer_id)
    if not can_manage_volunteer(volunteer):
        raise ApiError(
            403,
            "FORBIDDEN",
            "Only the volunteer or an administrator can update this profile.",
        )

    data = validate_volunteer_update(get_json_object())
    volunteer.active = data["active"]
    db.session.commit()
    return jsonify(ok=True, volunteer=serialize_volunteer(volunteer))
