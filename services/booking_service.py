"""Booking orchestration service handling validation, atomic reservation, and SNS dispatch."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

from models.schemas import (
    generate_booking_id,
    sanitize_text,
    utc_now_iso,
    validate_and_price_seats,
)
from services.dynamodb_service import BaseDatabaseAdapter, DatabaseError
from services.sns_service import SNSService

logger = logging.getLogger(__name__)


class BookingService:
    """Coordinates booking validation, atomic DB reservation, cancellation, and notifications."""

    def __init__(self, db: BaseDatabaseAdapter, sns: SNSService, max_seats: int = 10) -> None:
        self.db = db
        self.sns = sns
        self.max_seats = max_seats

    def create_booking(
        self,
        user: Any,
        show_id: str,
        raw_seats: List[str],
        payment_method: str = "Demo Card",
    ) -> Dict[str, Any]:
        """Validate seats & compute price server-side, atomically reserve seats, and notify."""
        show = self.db.get_show(show_id)
        if not show:
            raise DatabaseError("Selected showtime does not exist.")

        movie = self.db.get_movie(show["movie_id"])
        cinema = self.db.get_cinema(show["cinema_id"])
        if not movie or not cinema:
            raise DatabaseError("Show metadata is incomplete.")

        selected_seats, total_amount, category_counts = validate_and_price_seats(
            raw_seats, show, max_seats=self.max_seats
        )

        allowed_methods = {"Demo Card", "Demo UPI", "Demo Wallet"}
        clean_payment = sanitize_text(payment_method, 40)
        if clean_payment not in allowed_methods:
            clean_payment = "Demo Card"

        booking_id = generate_booking_id()
        now_iso = utc_now_iso()
        booking_record: Dict[str, Any] = {
            "booking_id": booking_id,
            "user_id": user.user_id,
            "user_name": user.name,
            "user_email": user.email,
            "show_id": show_id,
            "movie_id": movie["movie_id"],
            "movie_title": movie["title"],
            "movie_poster": movie.get("poster_url", ""),
            "cinema_id": cinema["cinema_id"],
            "cinema_name": cinema["cinema_name"],
            "city": cinema["city"],
            "show_date": show["show_date"],
            "show_time": show["show_time"],
            "selected_seats": selected_seats,
            "seat_categories": category_counts,
            "ticket_count": len(selected_seats),
            "total_amount": total_amount,
            "booking_status": "CONFIRMED",
            "payment_mode": f"{clean_payment} (Academic Demo)",
            "sns_notified": False,
            "sns_status": "pending",
            "sns_message_id": None,
            "created_at": now_iso,
        }

        expected_version = int(show.get("seat_version", 0))
        confirmed_booking = self.db.reserve_seats_and_create_booking(
            show_id=show_id,
            expected_version=expected_version,
            seats_to_book=selected_seats,
            booking=booking_record,
        )

        # Dispatch SNS notification after DB transaction commits
        sns_result = self.sns.send_booking_notification(confirmed_booking, event_type="CONFIRMED")
        self.db.update_booking_notification(
            booking_id=confirmed_booking["booking_id"],
            sns_notified=sns_result["notified"],
            sns_status=sns_result["status"],
            sns_message_id=sns_result.get("message_id"),
        )
        confirmed_booking["sns_notified"] = sns_result["notified"]
        confirmed_booking["sns_status"] = sns_result["status"]
        confirmed_booking["sns_message_id"] = sns_result.get("message_id")
        confirmed_booking["sns_detail"] = sns_result.get("detail", "")
        return confirmed_booking

    def cancel_booking(self, booking_id: str, user_id: str) -> Dict[str, Any]:
        """Cancel an eligible confirmed booking belonging to user_id and release seats atomically."""
        booking = self.db.get_booking(booking_id)
        if not booking:
            raise DatabaseError("Booking not found.")
        if booking.get("user_id") != user_id:
            raise DatabaseError("You do not have permission to cancel this booking.")
        if booking.get("booking_status") != "CONFIRMED":
            raise DatabaseError("Only confirmed bookings can be cancelled.")

        if not self.is_booking_cancellable(booking):
            raise DatabaseError("Past showtimes cannot be cancelled.")

        cancelled = self.db.cancel_booking_and_release_seats(booking_id=booking_id, user_id=user_id)
        sns_result = self.sns.send_booking_notification(cancelled, event_type="CANCELLED")
        cancelled["sns_detail"] = sns_result.get("detail", "")
        return cancelled

    @staticmethod
    def is_booking_cancellable(booking: Dict[str, Any]) -> bool:
        """Check if booking is CONFIRMED and show date is today or in the future."""
        if booking.get("booking_status") != "CONFIRMED":
            return False
        show_date_str = booking.get("show_date", "")
        try:
            show_dt = datetime.strptime(show_date_str, "%Y-%m-%d").date()
            today = datetime.now(timezone.utc).date()
            return show_dt >= today
        except ValueError:
            return True
