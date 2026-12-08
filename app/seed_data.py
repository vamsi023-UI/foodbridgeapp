"""Idempotent sample-data loader for FoodBridge.

The records mirror the frontend's first-visit localStorage seed so the future
API can expose the same data without changing the existing website.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from .extensions import db
from .models import Donation, FoodRequest, Ngo, NgoConnection, Volunteer

NGO_SEEDS: tuple[dict[str, Any], ...] = (
    {
        "id": "annapurna",
        "name": "Annapurna Seva Trust",
        "short_name": "AST",
        "area": "Indiranagar",
        "focus": "Hot meals for community kitchens and night shelters.",
        "needs": ["Cooked meals", "Serving help"],
        "latitude": 12.9780,
        "longitude": 77.6380,
        "response_time": "Usually responds in 2 hrs",
        "tone": None,
    },
    {
        "id": "greenplate",
        "name": "GreenPlate Collective",
        "short_name": "GPC",
        "area": "Koramangala",
        "focus": "Rescues market surplus and turns it into fresh meal boxes.",
        "needs": ["Fruits", "Vegetables"],
        "latitude": 12.9340,
        "longitude": 77.6200,
        "response_time": "Usually responds in 1 hr",
        "tone": "tone-2",
    },
    {
        "id": "midnight",
        "name": "The Midnight Kitchen",
        "short_name": "MK",
        "area": "Shivajinagar",
        "focus": "Warm late-night meals for people sleeping rough.",
        "needs": ["Cooked meals", "Packaging"],
        "latitude": 12.9855,
        "longitude": 77.6050,
        "response_time": "Usually responds in 3 hrs",
        "tone": "tone-3",
    },
    {
        "id": "nourish",
        "name": "Nourish Bengaluru",
        "short_name": "NB",
        "area": "HSR Layout",
        "focus": "Family ration kits and pantry staples for weekly support.",
        "needs": ["Packaged food", "Dairy"],
        "latitude": 12.9120,
        "longitude": 77.6460,
        "response_time": "Usually responds same day",
        "tone": None,
    },
    {
        "id": "sunrise",
        "name": "Sunrise Meal Mission",
        "short_name": "SMM",
        "area": "Malleshwaram",
        "focus": "Breakfast programmes for government school children.",
        "needs": ["Bakery items", "Fruits"],
        "latitude": 13.0020,
        "longitude": 77.5660,
        "response_time": "Usually responds in 2 hrs",
        "tone": "tone-2",
    },
    {
        "id": "zerowaste",
        "name": "Zero Waste Sisters",
        "short_name": "ZWS",
        "area": "Jayanagar",
        "focus": "Surplus rescue, community fridges and neighbourhood composting.",
        "needs": ["Vegetables", "Bakery items"],
        "latitude": 12.9290,
        "longitude": 77.5850,
        "response_time": "Usually responds in 4 hrs",
        "tone": "tone-3",
    },
)

VOLUNTEER_SEEDS: tuple[dict[str, Any], ...] = (
    {
        "id": "VOL-101",
        "name": "Meera Krishnan",
        "phone": "9845012345",
        "area": "Indiranagar",
        "role": "Delivery rider",
        "availability": "Anytime",
        "active": True,
        "deliveries": 24,
        "joined_at": date(2026, 8, 14),
    },
    {
        "id": "VOL-102",
        "name": "Arjun Shetty",
        "phone": "9845023456",
        "area": "Koramangala",
        "role": "Van driver",
        "availability": "Weekends",
        "active": True,
        "deliveries": 17,
        "joined_at": date(2026, 9, 2),
    },
    {
        "id": "VOL-103",
        "name": "Fatima Noor",
        "phone": "9845034567",
        "area": "Shivajinagar",
        "role": "Sorting & packing",
        "availability": "Weekdays",
        "active": True,
        "deliveries": 31,
        "joined_at": date(2026, 7, 21),
    },
    {
        "id": "VOL-104",
        "name": "David Fernandes",
        "phone": "9845045678",
        "area": "HSR Layout",
        "role": "Pickup coordinator",
        "availability": "Evenings",
        "active": True,
        "deliveries": 8,
        "joined_at": date(2026, 10, 5),
    },
    {
        "id": "VOL-105",
        "name": "Sneha Patil",
        "phone": "9845056789",
        "area": "Whitefield",
        "role": "Delivery rider",
        "availability": "Weekends",
        "active": False,
        "deliveries": 12,
        "joined_at": date(2026, 6, 18),
    },
    {
        "id": "VOL-106",
        "name": "Vikram Rao",
        "phone": "9845067890",
        "area": "Jayanagar",
        "role": "Van driver",
        "availability": "Weekdays",
        "active": True,
        "deliveries": 6,
        "joined_at": date(2026, 10, 27),
    },
)

DONATION_SEEDS: tuple[dict[str, Any], ...] = (
    {
        "id": "FD-1041",
        "food_name": "Vegetable Pulao & Raita",
        "donor_name": "Ananya Rao",
        "category": "Cooked Meals",
        "quantity": 25,
        "unit": "Servings",
        "pickup_location": "Indiranagar Community Hall, 100 Feet Road",
        "contact_number": "98450 11221",
        "description": (
            "Freshly cooked this evening. Contains rice, mixed vegetables, "
            "ghee and dairy in the raita."
        ),
        "status": "Available",
        "prep_hours": -1.5,
        "expiry_hours": 3,
        "created_hours": -2,
    },
    {
        "id": "FD-1042",
        "food_name": "Heirloom Tomato & Spinach Harvest",
        "donor_name": "Ravi Kumar",
        "category": "Vegetables",
        "quantity": 8,
        "unit": "kg",
        "pickup_location": "Koramangala Farmers Market, 5th Block",
        "contact_number": "98450 22332",
        "description": (
            "Picked this morning from a small farm. Slight cosmetic marks, "
            "perfectly good to cook."
        ),
        "status": "Available",
        "prep_hours": -3,
        "expiry_hours": 6,
        "created_hours": -3.5,
    },
    {
        "id": "FD-1043",
        "food_name": "Assorted Fruit Crates",
        "donor_name": "Green Basket Grocers",
        "category": "Fruits",
        "quantity": 12,
        "unit": "kg",
        "pickup_location": "Malleshwaram Fruit Mandi, 8th Cross",
        "contact_number": "98450 33443",
        "description": (
            "Bananas, guavas and apples from today's surplus. Best enjoyed "
            "over the next two days."
        ),
        "status": "Available",
        "prep_hours": -4,
        "expiry_hours": 9,
        "created_hours": -4.5,
    },
    {
        "id": "FD-1044",
        "food_name": "Sourdough Loaves & Buns",
        "donor_name": "The Bread Story",
        "category": "Bakery Items",
        "quantity": 30,
        "unit": "Packs",
        "pickup_location": "Jayamahal Bakery, Cantonment Road",
        "contact_number": "98450 44554",
        "description": (
            "Baked early today. Contains wheat and gluten. Packed in paper "
            "bags."
        ),
        "status": "Available",
        "prep_hours": -1,
        "expiry_hours": 1.5,
        "created_hours": -1.3,
    },
    {
        "id": "FD-1045",
        "food_name": "Pantry Staples Pack",
        "donor_name": "Sri Lakshmi Stores",
        "category": "Packaged Food",
        "quantity": 40,
        "unit": "Packs",
        "pickup_location": "Whitefield Main Road, near Hope Farm",
        "contact_number": "98450 55665",
        "description": (
            "Sealed packets of rice, lentils and spices, well within their "
            "best-before date."
        ),
        "status": "Available",
        "prep_hours": -7,
        "expiry_hours": 17,
        "created_hours": -7.5,
    },
    {
        "id": "FD-1046",
        "food_name": "Fresh Dairy Selection",
        "donor_name": "Nandini Distributors",
        "category": "Dairy Products",
        "quantity": 15,
        "unit": "kg",
        "pickup_location": "HSR Layout Sector 2, 27th Main Road",
        "contact_number": "98450 66776",
        "description": (
            "Chilled milk, curd and paneer packs from a cancelled order. "
            "Kept in cold storage until pickup."
        ),
        "status": "Available",
        "prep_hours": -0.75,
        "expiry_hours": 1,
        "created_hours": -1,
    },
    {
        "id": "FD-1047",
        "food_name": "Lemon Rice & Vada",
        "donor_name": "Sree Sathya Trust",
        "category": "Cooked Meals",
        "quantity": 18,
        "unit": "Servings",
        "pickup_location": "BTM Layout Temple Kitchen, 2nd Stage",
        "contact_number": "98450 77887",
        "description": (
            "Packed in individual boxes. Contains peanuts and mustard seeds."
        ),
        "status": "Reserved",
        "prep_hours": -3.5,
        "expiry_hours": 1.5,
        "created_hours": -4,
    },
    {
        "id": "FD-1048",
        "food_name": "Mixed Vegetable Boxes",
        "donor_name": "Kisan Connect",
        "category": "Vegetables",
        "quantity": 10,
        "unit": "kg",
        "pickup_location": "Yeshwanthpur Mandi, Gate 3",
        "contact_number": "98450 88998",
        "description": "Seasonal vegetables sorted into family-sized boxes.",
        "status": "Collected",
        "prep_hours": -27,
        "expiry_hours": -23,
        "created_hours": -28,
    },
    {
        "id": "FD-1049",
        "food_name": "Seasonal Fruit Crates",
        "donor_name": "Horticulture Co-op",
        "category": "Fruits",
        "quantity": 20,
        "unit": "kg",
        "pickup_location": "Jayanagar 4th Block Market",
        "contact_number": "98450 99009",
        "description": (
            "Ripe seasonal fruit that needs to be eaten or frozen today."
        ),
        "status": "Available",
        "prep_hours": -5,
        "expiry_hours": 10,
        "created_hours": -5.5,
    },
    {
        "id": "FD-1050",
        "food_name": "Poha & Idli Breakfast",
        "donor_name": "Electronic City Food Court",
        "category": "Cooked Meals",
        "quantity": 35,
        "unit": "Servings",
        "pickup_location": "Electronic City Phase 1, Food Court",
        "contact_number": "98451 10010",
        "description": (
            "Morning breakfast surplus, packed hygienically in foil boxes."
        ),
        "status": "Collected",
        "prep_hours": -31,
        "expiry_hours": -27,
        "created_hours": -32,
    },
    {
        "id": "FD-1051",
        "food_name": "Home-Style Veg Thali",
        "donor_name": "Asha Devi",
        "category": "Other",
        "quantity": 30,
        "unit": "Servings",
        "pickup_location": "Yelahanka New Town, Sector 4",
        "contact_number": "98451 21121",
        "description": (
            "Fresh home-style thali trays with dal, sabzi, rice and roti. "
            "Packed individually."
        ),
        "status": "Available",
        "prep_hours": -8,
        "expiry_hours": 23,
        "created_hours": -8.5,
    },
    {
        "id": "FD-1052",
        "food_name": "Warm Millet Khichdi",
        "donor_name": "Hebbal Community Kitchen",
        "category": "Cooked Meals",
        "quantity": 20,
        "unit": "Servings",
        "pickup_location": "Hebbal Lake Road, near the park",
        "contact_number": "98451 32232",
        "description": (
            "Light millet khichdi with vegetables, prepared for a community "
            "lunch."
        ),
        "status": "Available",
        "prep_hours": -1.5,
        "expiry_hours": 3,
        "created_hours": -2.2,
    },
)

REQUEST_SEEDS: tuple[dict[str, Any], ...] = (
    {
        "id": "RQ-3001",
        "donation_id": "FD-1041",
        "ngo_id": "greenplate",
        "status": "Pending",
        "note": "We can bring two volunteers and collect by 7 pm.",
        "hours_ago": 55 / 60,
    },
    {
        "id": "RQ-3002",
        "donation_id": "FD-1047",
        "ngo_id": "sunrise",
        "status": "Approved",
        "note": "Breakfast team will collect in the NGO van.",
        "hours_ago": 3,
    },
    {
        "id": "RQ-3003",
        "donation_id": "FD-1044",
        "ngo_id": "midnight",
        "status": "Rejected",
        "note": "Could use these for the late-night round.",
        "hours_ago": 2,
    },
    {
        "id": "RQ-3004",
        "donation_id": "FD-1048",
        "ngo_id": "zerowaste",
        "status": "Collected",
        "note": "Sorted and shared with four families.",
        "hours_ago": 27,
    },
    {
        "id": "RQ-3005",
        "donation_id": "FD-1050",
        "ngo_id": "annapurna",
        "status": "Collected",
        "note": "Delivered warm to the morning shelter.",
        "hours_ago": 32,
    },
)

CONNECTION_SEEDS: tuple[str, ...] = ("greenplate",)

LOCATION_LOOKUP: tuple[dict[str, Any], ...] = (
    {
        "area": "Indiranagar",
        "terms": ("indiranagar",),
        "lat": 12.9784,
        "lng": 77.6408,
    },
    {
        "area": "Koramangala",
        "terms": ("koramangala",),
        "lat": 12.9352,
        "lng": 77.6245,
    },
    {
        "area": "Malleshwaram",
        "terms": ("malleshwaram", "malleswaram"),
        "lat": 13.0035,
        "lng": 77.5648,
    },
    {
        "area": "Jayanagar",
        "terms": ("jayanagar",),
        "lat": 12.9250,
        "lng": 77.5938,
    },
    {
        "area": "Jayamahal",
        "terms": ("jayamahal", "cantonment"),
        "lat": 12.9972,
        "lng": 77.5963,
    },
    {
        "area": "Whitefield",
        "terms": ("whitefield",),
        "lat": 12.9698,
        "lng": 77.7500,
    },
    {
        "area": "HSR Layout",
        "terms": ("hsr",),
        "lat": 12.9121,
        "lng": 77.6446,
    },
    {
        "area": "BTM Layout",
        "terms": ("btm",),
        "lat": 12.9166,
        "lng": 77.6101,
    },
    {
        "area": "Yeshwanthpur",
        "terms": ("yeshwanthpur", "yeshwantpur"),
        "lat": 13.0284,
        "lng": 77.5540,
    },
    {
        "area": "Electronic City",
        "terms": ("electronic city",),
        "lat": 12.8452,
        "lng": 77.6602,
    },
    {
        "area": "Hebbal",
        "terms": ("hebbal",),
        "lat": 13.0358,
        "lng": 77.5970,
    },
    {
        "area": "Yelahanka",
        "terms": ("yelahanka",),
        "lat": 13.1007,
        "lng": 77.5963,
    },
    {
        "area": "Shivajinagar",
        "terms": ("shivajinagar",),
        "lat": 12.9855,
        "lng": 77.6050,
    },
    {
        "area": "Rajajinagar",
        "terms": ("rajajinagar",),
        "lat": 12.9916,
        "lng": 77.5528,
    },
    {
        "area": "Frazer Town",
        "terms": ("frazer", "frazer town"),
        "lat": 13.0007,
        "lng": 77.6190,
    },
    {
        "area": "Domlur",
        "terms": ("domlur",),
        "lat": 12.9609,
        "lng": 77.6387,
    },
    {
        "area": "Bellandur",
        "terms": ("bellandur",),
        "lat": 12.9260,
        "lng": 77.6767,
    },
    {
        "area": "Banashankari",
        "terms": ("banashankari",),
        "lat": 12.9255,
        "lng": 77.5468,
    },
    {
        "area": "Basavanagudi",
        "terms": ("basavanagudi",),
        "lat": 12.9422,
        "lng": 77.5738,
    },
    {
        "area": "Central Bengaluru",
        "terms": ("central bengaluru", "bengaluru"),
        "lat": 12.9716,
        "lng": 77.5946,
    },
)

SEED_COUNTS = {
    "ngos": len(NGO_SEEDS),
    "donations": len(DONATION_SEEDS),
    "food_requests": len(REQUEST_SEEDS),
    "volunteers": len(VOLUNTEER_SEEDS),
    "ngo_connections": len(CONNECTION_SEEDS),
}


def _stamp_at_offset(now: datetime, hours: float) -> datetime:
    """Mirror the frontend's five-minute timestamp rounding."""

    stamp = now + timedelta(hours=hours)
    stamp = stamp.replace(second=0, microsecond=0)
    rounded_minutes = ((stamp.minute + 2) // 5) * 5
    if rounded_minutes >= 60:
        return stamp.replace(minute=0) + timedelta(hours=1)
    return stamp.replace(minute=rounded_minutes)


def _coordinates_for_location(
    location: str, seed_index: int
) -> tuple[float, float]:
    """Mirror the frontend's approximate Bengaluru coordinate lookup."""

    text = str(location or "").lower()
    match = next(
        (
            entry
            for entry in LOCATION_LOOKUP
            if any(term in text for term in entry["terms"])
        ),
        LOCATION_LOOKUP[-1],
    )
    jitter = 0.006
    lat_offset = ((seed_index % 5) - 2) * jitter
    lng_offset = (((seed_index * 3) % 5) - 2) * jitter
    return match["lat"] + lat_offset, match["lng"] + lng_offset


def _donation_records(now: datetime) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for index, row in enumerate(DONATION_SEEDS):
        prep = _stamp_at_offset(now, row["prep_hours"])
        expiry = _stamp_at_offset(now, row["expiry_hours"])
        created_at = now + timedelta(hours=row["created_hours"])
        latitude, longitude = _coordinates_for_location(
            row["pickup_location"], index
        )
        ngo_id = None
        if row["status"] == "Reserved":
            ngo_id = "sunrise"
        elif row["status"] == "Collected":
            ngo_id = "greenplate"

        records.append(
            {
                "id": row["id"],
                "food_name": row["food_name"],
                "donor_name": row["donor_name"],
                "category": row["category"],
                "quantity": Decimal(str(row["quantity"])),
                "unit": row["unit"],
                "prep_date": prep.date(),
                "prep_time": prep.time(),
                "expiry_time": expiry.time(),
                "pickup_location": row["pickup_location"],
                "contact_number": row["contact_number"],
                "description": row["description"],
                "status": row["status"],
                "created_at": created_at,
                "completed_at": (
                    created_at if row["status"] == "Collected" else None
                ),
                "ngo_id": ngo_id,
                "latitude": latitude,
                "longitude": longitude,
            }
        )
    return records


def _request_records(now: datetime) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for row in REQUEST_SEEDS:
        created_at = now - timedelta(hours=row["hours_ago"])
        records.append(
            {
                "id": row["id"],
                "donation_id": row["donation_id"],
                "ngo_id": row["ngo_id"],
                "status": row["status"],
                "note": row["note"],
                "created_at": created_at,
                "updated_at": created_at,
            }
        )
    return records


def seed_database(now: datetime | None = None) -> dict[str, dict[str, int]]:
    """Insert missing sample records without overwriting existing rows."""

    seed_time = now or datetime.now()
    summary: dict[str, dict[str, int]] = {}

    def _track(table: str, inserted: bool) -> None:
        bucket = summary.setdefault(table, {"inserted": 0, "existing": 0})
        bucket["inserted" if inserted else "existing"] += 1

    try:
        for data in NGO_SEEDS:
            exists = db.session.get(Ngo, data["id"]) is not None
            if not exists:
                db.session.add(Ngo(**data))
            _track("ngos", not exists)
        db.session.flush()

        for data in _donation_records(seed_time):
            exists = db.session.get(Donation, data["id"]) is not None
            if not exists:
                db.session.add(Donation(**data))
            _track("donations", not exists)
        db.session.flush()

        for data in _request_records(seed_time):
            exists = db.session.get(FoodRequest, data["id"]) is not None
            if not exists:
                db.session.add(FoodRequest(**data))
            _track("food_requests", not exists)
        db.session.flush()

        for data in VOLUNTEER_SEEDS:
            exists = db.session.get(Volunteer, data["id"]) is not None
            if not exists:
                db.session.add(Volunteer(**data))
            _track("volunteers", not exists)
        db.session.flush()

        for ngo_id in CONNECTION_SEEDS:
            exists = db.session.scalar(
                select(NgoConnection.id).where(
                    NgoConnection.ngo_id == ngo_id
                )
            )
            if exists is None:
                db.session.add(NgoConnection(ngo_id=ngo_id))
            _track("ngo_connections", exists is None)

        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    return summary
