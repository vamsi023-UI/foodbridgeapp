"""Status values shared by the FoodBridge models and seed data."""

from __future__ import annotations

DONATION_STATUSES: tuple[str, ...] = ("Available", "Reserved", "Collected")
REQUEST_STATUSES: tuple[str, ...] = ("Pending", "Approved", "Rejected", "Collected")

DONATION_STATUS_CHECK = (
    "status IN ('Available', 'Reserved', 'Collected')"
)
REQUEST_STATUS_CHECK = (
    "status IN ('Pending', 'Approved', 'Rejected', 'Collected')"
)

DONATION_CATEGORIES: tuple[str, ...] = (
    "Cooked Meals",
    "Vegetables",
    "Fruits",
    "Bakery Items",
    "Packaged Food",
    "Dairy Products",
    "Other",
)
