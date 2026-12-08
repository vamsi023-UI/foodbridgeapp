"""Health check endpoint for the FoodBridge API."""

from flask import Blueprint, jsonify

health_bp = Blueprint("health", __name__, url_prefix="/api/v1")


@health_bp.get("/health")
def health():
    """Return a lightweight liveness response.

    This endpoint intentionally does not query the database. It confirms that
    the Flask application is running without requiring MySQL to be installed.
    """

    return jsonify(
        ok=True,
        message="FoodBridge backend is running",
    )
