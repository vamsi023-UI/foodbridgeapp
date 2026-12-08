"""NGO partner and community connection endpoints."""

from __future__ import annotations

from flask import jsonify
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ...extensions import db
from ...models import Ngo, NgoConnection
from . import domain_bp
from .common import (
    ApiError,
    ensure_admin,
    get_json_object,
    serialize_connection,
    serialize_ngo,
    validate_connection,
)


@domain_bp.get("/ngos")
def list_ngos():
    """Return every NGO partner with permission flags."""

    ngos = db.session.scalars(select(Ngo).order_by(Ngo.id.asc())).all()
    return jsonify(ok=True, ngos=[serialize_ngo(ngo) for ngo in ngos])


@domain_bp.get("/ngos/<ngo_id>")
def get_ngo(ngo_id: str):
    """Return one NGO partner."""

    ngo = db.session.get(Ngo, ngo_id)
    if ngo is None:
        raise ApiError(404, "NOT_FOUND", "NGO not found.")
    return jsonify(ok=True, ngo=serialize_ngo(ngo))


@domain_bp.get("/connections")
def list_connections():
    """Return the community's saved NGO connections."""

    connections = db.session.scalars(
        select(NgoConnection).order_by(
            NgoConnection.connected_at.asc(), NgoConnection.id.asc()
        )
    ).all()
    return jsonify(
        ok=True,
        connections=[
            serialize_connection(connection) for connection in connections
        ],
    )


@domain_bp.post("/connections")
def create_connection():
    """Connect an NGO. This is a community-steward action."""

    ensure_admin()
    data = validate_connection(get_json_object())

    ngo = db.session.get(Ngo, data["ngo_id"])
    if ngo is None:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Please correct the highlighted fields.",
            fields={"ngo_id": "Choose a valid NGO."},
        )

    existing = db.session.scalar(
        select(NgoConnection).where(NgoConnection.ngo_id == ngo.id)
    )
    if existing is not None:
        return jsonify(
            ok=True, connection=serialize_connection(existing)
        )

    connection = NgoConnection(ngo_id=ngo.id)
    db.session.add(connection)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = db.session.scalar(
            select(NgoConnection).where(NgoConnection.ngo_id == ngo.id)
        )
        if existing is None:
            raise ApiError(
                409,
                "CONFLICT",
                "The connection could not be saved. Please try again.",
            )
        return jsonify(
            ok=True, connection=serialize_connection(existing)
        )

    return jsonify(
        ok=True, connection=serialize_connection(connection)
    ), 201


@domain_bp.delete("/connections/<ngo_id>")
def delete_connection(ngo_id: str):
    """Disconnect an NGO. This is a community-steward action."""

    ensure_admin()
    connection = db.session.scalar(
        select(NgoConnection).where(NgoConnection.ngo_id == ngo_id)
    )
    if connection is not None:
        db.session.delete(connection)
        db.session.commit()
    return jsonify(ok=True, message="NGO disconnected.")
