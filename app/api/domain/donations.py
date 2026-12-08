"""Donation CRUD and collection endpoints."""

from __future__ import annotations

from flask import current_app, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ...extensions import db
from ...media import (
    MediaValidationError,
    StorageError,
    get_storage,
    new_storage_key,
    process_image,
)
from ...models import Donation, FoodRequest
from ...models.base import utcnow
from ...notifications import (
    notify_donation_collected,
    notify_donation_created,
)
from . import domain_bp
from .common import (
    ApiError,
    can_collect_donation,
    can_manage_donation,
    coordinates_for_location,
    get_json_object,
    next_id,
    require_authenticated,
    seed_index_for_id,
    serialize_donation,
    serialize_request,
    validate_donation,
)


def _donation_or_404(donation_id: str) -> Donation:
    donation = db.session.get(Donation, donation_id)
    if donation is None:
        raise ApiError(404, "NOT_FOUND", "Donation not found.")
    return donation


def _media_quota_total(
    *, user_id: int | None = None, exclude_donation_id: str | None = None
) -> int:
    statement = select(func.coalesce(func.sum(Donation.image_size), 0))
    if user_id is not None:
        statement = statement.where(Donation.created_by_id == user_id)
    if exclude_donation_id is not None:
        statement = statement.where(Donation.id != exclude_donation_id)
    return int(db.session.scalar(statement) or 0)


def _limit_label(byte_count: int) -> str:
    if byte_count >= 1024 * 1024:
        return f"{byte_count / (1024 * 1024):g} MB"
    if byte_count >= 1024:
        return f"{byte_count / 1024:g} KB"
    return f"{byte_count} bytes"


def _delete_media_quietly(key: str | None, donation_id: str) -> None:
    if not key:
        return
    try:
        get_storage().delete(key)
    except StorageError as error:
        current_app.logger.warning(
            "Media cleanup failed for donation %s: %s",
            donation_id,
            error.__class__.__name__,
        )


def _media_storage():
    try:
        return get_storage()
    except StorageError as error:
        current_app.logger.warning(
            "Media storage is unavailable: %s", error.__class__.__name__
        )
        raise ApiError(
            503,
            "MEDIA_STORAGE_UNAVAILABLE",
            "Photo storage is temporarily unavailable. Please try again.",
        ) from error


@domain_bp.get("/donations")
def list_donations():
    """Return every donation. Contact details are redacted publicly."""

    donations = db.session.scalars(
        select(Donation).order_by(
            Donation.created_at.desc(), Donation.id.desc()
        )
    ).all()
    return jsonify(
        ok=True,
        donations=[serialize_donation(donation) for donation in donations],
    )


@domain_bp.get("/donations/<donation_id>")
def get_donation(donation_id: str):
    """Return one donation with permission-aware fields."""

    donation = _donation_or_404(donation_id)
    return jsonify(ok=True, donation=serialize_donation(donation))


@domain_bp.post("/donations")
def create_donation():
    """Create a donation owned by the signed-in account."""

    user = require_authenticated()
    data = validate_donation(get_json_object())

    identifier = next_id(Donation, Donation.id, "FD", 1060)
    latitude, longitude = coordinates_for_location(
        data["pickup_location"], seed_index_for_id(identifier)
    )
    donation = Donation(
        id=identifier,
        status="Available",
        created_by_id=user.id,
        latitude=latitude,
        longitude=longitude,
        **data,
    )
    db.session.add(donation)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ApiError(
            409,
            "CONFLICT",
            "The donation could not be created. Please try again.",
        ) from error

    notify_donation_created(donation)
    return jsonify(ok=True, donation=serialize_donation(donation)), 201


@domain_bp.patch("/donations/<donation_id>")
def update_donation(donation_id: str):
    """Update a donation owned by the signed-in account or an admin."""

    require_authenticated()
    donation = _donation_or_404(donation_id)
    if not can_manage_donation(donation):
        raise ApiError(
            403,
            "FORBIDDEN",
            "Only the donor who created this listing can edit it.",
        )

    data = validate_donation(get_json_object(), partial=True)
    if (
        "pickup_location" in data
        and data["pickup_location"] != donation.pickup_location
    ):
        latitude, longitude = coordinates_for_location(
            data["pickup_location"], seed_index_for_id(donation.id)
        )
        donation.latitude = latitude
        donation.longitude = longitude

    for key, value in data.items():
        setattr(donation, key, value)

    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ApiError(
            409,
            "CONFLICT",
            "The donation could not be updated. Please try again.",
        ) from error

    return jsonify(ok=True, donation=serialize_donation(donation))


@domain_bp.delete("/donations/<donation_id>")
def delete_donation(donation_id: str):
    """Delete a donation and its requests."""

    require_authenticated()
    donation = _donation_or_404(donation_id)
    if not can_manage_donation(donation):
        raise ApiError(
            403,
            "FORBIDDEN",
            "Only the donor who created this listing can delete it.",
        )

    image_key = donation.image_key
    db.session.delete(donation)
    db.session.commit()
    _delete_media_quietly(image_key, donation_id)
    return jsonify(ok=True, message="Donation removed.")


@domain_bp.post("/donations/<donation_id>/image")
def upload_donation_image(donation_id: str):
    """Upload or replace a food photo for a donation."""

    require_authenticated()
    donation = _donation_or_404(donation_id)
    if not can_manage_donation(donation):
        raise ApiError(
            403,
            "FORBIDDEN",
            "Only the donor who created this listing can change its photo.",
        )

    if request.mimetype != "multipart/form-data":
        raise ApiError(
            415,
            "UNSUPPORTED_MEDIA_TYPE",
            "Upload the photo using multipart/form-data.",
        )

    upload = request.files.get("image")
    if upload is None or not upload.filename:
        raise ApiError(
            422,
            "IMAGE_REQUIRED",
            "Choose a photo to upload.",
            fields={"image": "Choose a photo to upload."},
        )

    max_bytes = int(current_app.config["MEDIA_MAX_BYTES"])
    data = upload.read(max_bytes + 1)
    try:
        processed = process_image(
            data,
            upload.filename,
            max_bytes=max_bytes,
            max_dimension=int(
                current_app.config["MEDIA_MAX_DIMENSION"]
            ),
            max_pixels=int(current_app.config["MEDIA_MAX_PIXELS"]),
        )
    except MediaValidationError as error:
        raise ApiError(
            error.status,
            error.code,
            error.message,
            fields={"image": error.message},
        ) from error

    user_quota = int(current_app.config["MEDIA_USER_QUOTA_BYTES"])
    if user_quota and donation.created_by_id is not None:
        used = _media_quota_total(
            user_id=donation.created_by_id,
            exclude_donation_id=donation.id,
        )
        if used + processed.size > user_quota:
            message = (
                "This donor's photo storage limit of "
                f"{_limit_label(user_quota)} has been reached. Remove an "
                "existing photo before uploading another."
            )
            raise ApiError(
                409,
                "MEDIA_QUOTA_EXCEEDED",
                message,
                fields={"image": message},
            )

    total_quota = int(current_app.config["MEDIA_TOTAL_QUOTA_BYTES"])
    if total_quota:
        used_total = _media_quota_total(
            exclude_donation_id=donation.id
        )
        if used_total + processed.size > total_quota:
            raise ApiError(
                409,
                "MEDIA_STORAGE_FULL",
                "FoodBridge photo storage is currently full. "
                "Please try again later.",
            )

    storage = _media_storage()
    image_key = new_storage_key(donation.id, processed.extension)
    try:
        storage.save(image_key, processed.data, processed.content_type)
    except StorageError as error:
        current_app.logger.warning(
            "Media upload failed for donation %s: %s",
            donation.id,
            error.__class__.__name__,
        )
        raise ApiError(
            503,
            "MEDIA_STORAGE_UNAVAILABLE",
            "Photo storage is temporarily unavailable. Please try again.",
        ) from error

    old_key = donation.image_key
    donation.image_key = image_key
    donation.image_content_type = processed.content_type
    donation.image_size = processed.size
    donation.image_updated_at = utcnow()
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        _delete_media_quietly(image_key, donation.id)
        raise ApiError(
            409,
            "CONFLICT",
            "The photo could not be attached. Please try again.",
        ) from error
    except Exception:
        db.session.rollback()
        _delete_media_quietly(image_key, donation.id)
        raise

    if old_key != image_key:
        _delete_media_quietly(old_key, donation.id)
    return jsonify(ok=True, donation=serialize_donation(donation))


@domain_bp.delete("/donations/<donation_id>/image")
def delete_donation_image(donation_id: str):
    """Remove the current food photo from a donation."""

    require_authenticated()
    donation = _donation_or_404(donation_id)
    if not can_manage_donation(donation):
        raise ApiError(
            403,
            "FORBIDDEN",
            "Only the donor who created this listing can remove its photo.",
        )
    if not donation.image_key:
        raise ApiError(404, "NOT_FOUND", "This donation has no photo.")

    old_key = donation.image_key
    donation.image_key = None
    donation.image_content_type = None
    donation.image_size = None
    donation.image_updated_at = None
    db.session.commit()
    _delete_media_quietly(old_key, donation.id)
    return jsonify(ok=True, donation=serialize_donation(donation))


@domain_bp.post("/donations/<donation_id>/collect")
def collect_donation(donation_id: str):
    """Mark a reserved donation as collected."""

    require_authenticated()
    donation = _donation_or_404(donation_id)
    if not can_collect_donation(donation):
        raise ApiError(
            403,
            "FORBIDDEN",
            "Only the donor or the assigned NGO can collect this donation.",
        )
    if donation.status != "Reserved":
        raise ApiError(
            409,
            "INVALID_STATE",
            "Only a reserved donation can be marked collected.",
        )

    donation.status = "Collected"
    donation.completed_at = utcnow()
    requests = db.session.scalars(
        select(FoodRequest).where(
            FoodRequest.donation_id == donation.id,
            FoodRequest.status == "Approved",
        )
    ).all()
    for food_request in requests:
        food_request.status = "Collected"

    db.session.commit()
    notify_donation_collected(donation, requests)
    return jsonify(
        ok=True,
        donation=serialize_donation(donation),
        requests=[serialize_request(item) for item in requests],
    )
