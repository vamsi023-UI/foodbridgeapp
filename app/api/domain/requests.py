"""NGO food-request workflow endpoints."""

from __future__ import annotations

from flask import jsonify
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ...extensions import db
from ...models import Donation, FoodRequest, Ngo
from ...models.base import utcnow
from ...notifications import (
    notify_request_approved,
    notify_request_collected,
    notify_request_created,
    notify_request_rejected,
)
from . import domain_bp
from .common import (
    ApiError,
    can_approve_request,
    can_collect_request,
    get_json_object,
    is_admin,
    linked_ngo_id,
    next_id,
    require_authenticated,
    serialize_donation,
    serialize_request,
    validate_request,
)


def _request_or_404(request_id: str) -> FoodRequest:
    food_request = db.session.get(FoodRequest, request_id)
    if food_request is None:
        raise ApiError(404, "NOT_FOUND", "Food request not found.")
    return food_request


def _reject_other_pending(donation_id: str, keep_id: str) -> list[FoodRequest]:
    others = db.session.scalars(
        select(FoodRequest).where(
            FoodRequest.donation_id == donation_id,
            FoodRequest.id != keep_id,
            FoodRequest.status == "Pending",
        )
    ).all()
    for other in others:
        other.status = "Rejected"
    return others


@domain_bp.get("/requests")
def list_requests():
    """Return every food request in newest-first order."""

    requests = db.session.scalars(
        select(FoodRequest).order_by(
            FoodRequest.created_at.desc(), FoodRequest.id.desc()
        )
    ).all()
    return jsonify(
        ok=True,
        requests=[serialize_request(item) for item in requests],
    )


@domain_bp.get("/requests/<request_id>")
def get_request(request_id: str):
    """Return one food request."""

    food_request = _request_or_404(request_id)
    return jsonify(ok=True, request=serialize_request(food_request))


@domain_bp.post("/requests")
def create_request():
    """Create a pending request for an available donation."""

    user = require_authenticated()
    data = validate_request(get_json_object())

    donation = db.session.get(Donation, data["donation_id"])
    if donation is None:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Please correct the highlighted fields.",
            fields={"donation_id": "Choose an available donation."},
        )
    ngo = db.session.get(Ngo, data["ngo_id"])
    if ngo is None:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Please correct the highlighted fields.",
            fields={"ngo_id": "Choose a valid NGO."},
        )

    if not is_admin():
        if user.role != "ngo":
            raise ApiError(
                403,
                "FORBIDDEN",
                "Only an NGO account can request a donation.",
            )
        if linked_ngo_id() is None:
            raise ApiError(
                403,
                "NGO_NOT_LINKED",
                "This NGO account is not linked to an organisation yet.",
            )
        if linked_ngo_id() != ngo.id:
            raise ApiError(
                403,
                "FORBIDDEN",
                "You can only request food for your linked NGO.",
            )

    if donation.status != "Available":
        raise ApiError(
            409,
            "DONATION_UNAVAILABLE",
            "This donation is no longer available.",
        )

    duplicate = db.session.scalar(
        select(FoodRequest.id).where(
            FoodRequest.donation_id == donation.id,
            FoodRequest.ngo_id == ngo.id,
            FoodRequest.status == "Pending",
        )
    )
    if duplicate is not None:
        raise ApiError(
            409,
            "REQUEST_EXISTS",
            "This NGO already has a pending request for this donation.",
        )

    food_request = FoodRequest(
        id=next_id(FoodRequest, FoodRequest.id, "RQ", 3006),
        donation_id=donation.id,
        ngo_id=ngo.id,
        status="Pending",
        note=data["note"],
    )
    db.session.add(food_request)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ApiError(
            409,
            "CONFLICT",
            "The request could not be created. Please try again.",
        ) from error

    notify_request_created(food_request)
    return jsonify(ok=True, request=serialize_request(food_request)), 201


@domain_bp.post("/requests/<request_id>/approve")
def approve_request(request_id: str):
    """Approve a pending request and reserve its donation."""

    require_authenticated()
    food_request = _request_or_404(request_id)
    if not can_approve_request(food_request):
        raise ApiError(
            403,
            "FORBIDDEN",
            "Only the donor or an administrator can approve this request.",
        )
    if food_request.status != "Pending":
        raise ApiError(
            409,
            "INVALID_STATE",
            "Only a pending request can be approved.",
        )

    donation = food_request.donation
    if donation is None:
        raise ApiError(404, "NOT_FOUND", "Donation not found.")
    if donation.status != "Available":
        raise ApiError(
            409,
            "DONATION_UNAVAILABLE",
            "This donation has already been reserved or collected.",
        )

    food_request.status = "Approved"
    donation.status = "Reserved"
    donation.ngo_id = food_request.ngo_id
    rejected = _reject_other_pending(donation.id, food_request.id)

    db.session.commit()
    notify_request_approved(food_request)
    for rejected_request in rejected:
        notify_request_rejected(rejected_request, superseded=True)
    return jsonify(
        ok=True,
        request=serialize_request(food_request),
        donation=serialize_donation(donation),
        rejected_requests=[serialize_request(item) for item in rejected],
    )


@domain_bp.post("/requests/<request_id>/reject")
def reject_request(request_id: str):
    """Reject a pending request without changing the donation."""

    require_authenticated()
    food_request = _request_or_404(request_id)
    if not can_approve_request(food_request):
        raise ApiError(
            403,
            "FORBIDDEN",
            "Only the donor or an administrator can reject this request.",
        )
    if food_request.status != "Pending":
        raise ApiError(
            409,
            "INVALID_STATE",
            "Only a pending request can be rejected.",
        )

    food_request.status = "Rejected"
    db.session.commit()
    notify_request_rejected(food_request)
    return jsonify(ok=True, request=serialize_request(food_request))


@domain_bp.post("/requests/<request_id>/collect")
def collect_request(request_id: str):
    """Mark an approved request and its donation as collected."""

    require_authenticated()
    food_request = _request_or_404(request_id)
    if not can_collect_request(food_request):
        raise ApiError(
            403,
            "FORBIDDEN",
            "Only the donor, the assigned NGO, or an administrator can "
            "collect this request.",
        )
    if food_request.status != "Approved":
        raise ApiError(
            409,
            "INVALID_STATE",
            "Only an approved request can be collected.",
        )

    donation = food_request.donation
    if donation is None:
        raise ApiError(404, "NOT_FOUND", "Donation not found.")
    if donation.status != "Reserved":
        raise ApiError(
            409,
            "INVALID_STATE",
            "The donation is not currently reserved.",
        )

    food_request.status = "Collected"
    donation.status = "Collected"
    donation.completed_at = utcnow()
    donation.ngo_id = food_request.ngo_id

    db.session.commit()
    notify_request_collected(food_request)
    return jsonify(
        ok=True,
        request=serialize_request(food_request),
        donation=serialize_donation(donation),
    )
