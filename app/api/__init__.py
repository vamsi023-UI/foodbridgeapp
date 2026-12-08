"""FoodBridge API blueprints."""

from .domain import domain_bp
from .health import health_bp

__all__ = ["domain_bp", "health_bp"]
