"""Domain schemas, seat layout helpers, and server-side validation rules."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from flask_login import UserMixin


SEAT_ROWS: List[Tuple[str, str]] = [
    ("A", "Silver"),
    ("B", "Silver"),
    ("C", "Silver"),
    ("D", "Gold"),
    ("E", "Gold"),
    ("F", "Gold"),
    ("G", "Platinum"),
    ("H", "Platinum"),
]
SEATS_PER_ROW = 12
TOTAL_THEATER_SEATS = len(SEAT_ROWS) * SEATS_PER_ROW  # 96 seats

VALID_SEAT_CATEGORIES: Dict[str, str] = {
    f"{row}{col}": category
    for row, category in SEAT_ROWS
    for col in range(1, SEATS_PER_ROW + 1)
}

MOVIE_STATUSES = ("now_showing", "coming_soon")
BOOKING_STATUSES = ("CONFIRMED", "CANCELLED")
ALLOWED_TRAILER_HOSTS = {
    "www.youtube.com",
    "youtube.com",
    "youtu.be",
    "www.imdb.com",
    "vimeo.com",
    "player.vimeo.com",
}

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9\s\-()]{7,18}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^(0?[1-9]|1[0-2]):[0-5]\d\s?(AM|PM)$", re.IGNORECASE)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def generate_id(prefix: str) -> str:
    """Generate a compact URL-safe unique identifier."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def generate_booking_id() -> str:
    """Generate a readable unique booking reference like MM-20261215-A1B2C3."""
    date_part = datetime.now(timezone.utc).strftime("%Y%m%d")
    rand_part = uuid.uuid4().hex[:6].upper()
    return f"MM-{date_part}-{rand_part}"


def sanitize_text(value: Any, max_length: int = 500) -> str:
    """Ensure input is a clean string stripped of control characters and NoSQL operator prefixes."""
    if value is None or isinstance(value, (dict, list)):
        return ""
    cleaned = str(value).strip()
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", cleaned)
    if cleaned.startswith("$"):
        cleaned = cleaned.lstrip("$").strip()
    return cleaned[:max_length]


def validate_email(email: str) -> bool:
    return bool(email and len(email) <= 254 and EMAIL_RE.match(email))


def validate_phone(phone: str) -> bool:
    digits = re.sub(r"\D", "", phone or "")
    return bool(PHONE_RE.match(phone or "") and 7 <= len(digits) <= 15)


def validate_password_strength(password: str) -> Optional[str]:
    """Return an error message if password does not meet complexity policy."""
    if not password or len(password) < 8:
        return "Password must be at least 8 characters long."
    if len(password) > 128:
        return "Password must not exceed 128 characters."
    if not re.search(r"[A-Z]", password):
        return "Password must include at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return "Password must include at least one lowercase letter."
    if not re.search(r"[0-9]", password):
        return "Password must include at least one digit."
    return None


def validate_safe_url(url: str, allow_relative: bool = True) -> bool:
    """Allow only relative static paths or https/http URLs without javascript: schemes."""
    if not url:
        return True
    if allow_relative and url.startswith("/static/"):
        return ".." not in url
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def normalize_pricing(pricing: Optional[Dict[str, Any]]) -> Dict[str, float]:
    """Normalize show category pricing into float values."""
    defaults = {"Silver": 180.0, "Gold": 280.0, "Platinum": 450.0}
    if not isinstance(pricing, dict):
        return defaults
    result = {}
    for tier, default_val in defaults.items():
        raw = pricing.get(tier, default_val)
        try:
            val = round(float(raw), 2)
            result[tier] = val if val > 0 else default_val
        except (TypeError, ValueError):
            result[tier] = default_val
    return result


def get_seat_category(seat_id: str) -> Optional[str]:
    """Return seat category ('Silver', 'Gold', 'Platinum') or None if invalid."""
    return VALID_SEAT_CATEGORIES.get(str(seat_id).upper().strip())


def build_seat_map(show: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Build row-by-row seat metadata for rendering the interactive seat selector."""
    booked = set(show.get("booked_seats") or [])
    blocked = set(show.get("blocked_seats") or [])
    pricing = normalize_pricing(show.get("pricing"))

    rows_data: List[Dict[str, Any]] = []
    for row_label, category in SEAT_ROWS:
        seats = []
        price = pricing[category]
        for col in range(1, SEATS_PER_ROW + 1):
            seat_id = f"{row_label}{col}"
            if seat_id in booked:
                status = "booked"
            elif seat_id in blocked:
                status = "blocked"
            else:
                status = "available"
            seats.append(
                {
                    "seat_id": seat_id,
                    "row": row_label,
                    "col": col,
                    "category": category,
                    "price": price,
                    "status": status,
                }
            )
        rows_data.append(
            {
                "row": row_label,
                "category": category,
                "price": price,
                "seats": seats,
            }
        )
    return rows_data


def validate_and_price_seats(
    seat_ids: List[str],
    show: Dict[str, Any],
    max_seats: int = 10,
) -> Tuple[List[str], float, Dict[str, int]]:
    """Validate selected seats against theater layout and availability, returning canonical list & server price."""
    if not isinstance(seat_ids, list) or not seat_ids:
        raise ValueError("Please select at least one seat.")

    normalized: List[str] = []
    seen = set()
    for raw in seat_ids:
        seat = sanitize_text(raw, 6).upper()
        if seat not in VALID_SEAT_CATEGORIES:
            raise ValueError(f"Invalid seat identifier: {seat or raw}")
        if seat not in seen:
            seen.add(seat)
            normalized.append(seat)

    if len(normalized) > max_seats:
        raise ValueError(f"You can book at most {max_seats} seats per transaction.")

    booked = set(show.get("booked_seats") or [])
    blocked = set(show.get("blocked_seats") or [])

    conflicts = [s for s in normalized if s in booked]
    if conflicts:
        raise ValueError(f"Seats already booked: {', '.join(conflicts)}")

    unavailable = [s for s in normalized if s in blocked]
    if unavailable:
        raise ValueError(f"Seats currently unavailable: {', '.join(unavailable)}")

    pricing = normalize_pricing(show.get("pricing"))
    total = 0.0
    category_counts: Dict[str, int] = {"Silver": 0, "Gold": 0, "Platinum": 0}
    for seat in normalized:
        cat = VALID_SEAT_CATEGORIES[seat]
        category_counts[cat] += 1
        total += pricing[cat]

    # Sort deterministically by row then seat number
    normalized.sort(key=lambda s: (s[0], int(s[1:])))
    return normalized, round(total, 2), category_counts


def to_dynamodb_compatible(data: Any) -> Any:
    """Recursively convert floats to Decimal for Boto3 DynamoDB compatibility."""
    if isinstance(data, float):
        return Decimal(str(round(data, 2)))
    if isinstance(data, dict):
        return {k: to_dynamodb_compatible(v) for k, v in data.items()}
    if isinstance(data, list):
        return [to_dynamodb_compatible(v) for v in data]
    return data


def from_dynamodb_compatible(data: Any) -> Any:
    """Recursively convert DynamoDB Decimal values into standard Python int/float."""
    if isinstance(data, Decimal):
        return int(data) if data % 1 == 0 else float(data)
    if isinstance(data, dict):
        return {k: from_dynamodb_compatible(v) for k, v in data.items()}
    if isinstance(data, list):
        return [from_dynamodb_compatible(v) for v in data]
    return data


class AuthUser(UserMixin):
    """Flask-Login user wrapper backed by user dictionary record."""

    def __init__(self, record: Dict[str, Any]):
        self.user_id: str = record["user_id"]
        self.name: str = record["name"]
        self.email: str = record["email"]
        self.phone: str = record.get("phone", "")
        self.role: str = record.get("role", "user")
        self.created_at: str = record.get("created_at", "")
        self._record = record

    def get_id(self) -> str:
        return self.user_id

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"
