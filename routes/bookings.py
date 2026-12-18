"""Interactive seat selection, checkout, booking confirmation, and My Bookings routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from models.schemas import (
    build_seat_map,
    normalize_pricing,
    sanitize_text,
    validate_and_price_seats,
)
from services.booking_service import BookingService
from services.dynamodb_service import DatabaseError, SeatConflictError
from utils.security import rate_limit

bookings_bp = Blueprint("bookings", __name__)


def _parse_seats_input(raw_seats: str) -> List[str]:
    if not raw_seats:
        return []
    return [s.strip().upper() for s in raw_seats.split(",") if s.strip()]


@bookings_bp.route("/shows/<show_id>/seats")
def seat_selection(show_id: str):
    db = current_app.extensions["db"]
    show = db.get_show(sanitize_text(show_id, 60))
    if not show:
        abort(404)

    movie = db.get_movie(show["movie_id"])
    cinema = db.get_cinema(show["cinema_id"])
    if not movie or not cinema:
        abort(404)

    show_copy = dict(show)
    show_copy["pricing"] = normalize_pricing(show.get("pricing"))
    seat_rows = build_seat_map(show_copy)

    return render_template(
        "seat_selection.html",
        show=show_copy,
        movie=movie,
        cinema=cinema,
        seat_rows=seat_rows,
        max_seats=current_app.config["MAX_SEATS_PER_BOOKING"],
    )


@bookings_bp.route("/api/shows/<show_id>/seats")
def seat_availability_api(show_id: str):
    db = current_app.extensions["db"]
    show = db.get_show(sanitize_text(show_id, 60))
    if not show:
        return jsonify({"error": "Show not found"}), 404
    return jsonify(
        {
            "show_id": show["show_id"],
            "available_seats": show.get("available_seats", 0),
            "booked_seats": show.get("booked_seats", []),
            "blocked_seats": show.get("blocked_seats", []),
            "seat_version": show.get("seat_version", 0),
            "pricing": normalize_pricing(show.get("pricing")),
        }
    )


@bookings_bp.route("/bookings/checkout", methods=["POST"])
@login_required
def checkout():
    db = current_app.extensions["db"]
    show_id = sanitize_text(request.form.get("show_id"), 60)
    raw_seats = sanitize_text(request.form.get("selected_seats"), 300)
    seat_list = _parse_seats_input(raw_seats)

    show = db.get_show(show_id)
    if not show:
        flash("Selected showtime was not found.", "danger")
        return redirect(url_for("main.cinemas"))

    movie = db.get_movie(show["movie_id"])
    cinema = db.get_cinema(show["cinema_id"])
    if not movie or not cinema:
        flash("Show details are incomplete.", "danger")
        return redirect(url_for("main.cinemas"))

    try:
        selected_seats, total_amount, category_counts = validate_and_price_seats(
            seat_list, show, max_seats=current_app.config["MAX_SEATS_PER_BOOKING"]
        )
    except ValueError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("bookings.seat_selection", show_id=show_id))

    pricing = normalize_pricing(show.get("pricing"))
    return render_template(
        "checkout.html",
        show=show,
        movie=movie,
        cinema=cinema,
        selected_seats=selected_seats,
        selected_seats_csv=",".join(selected_seats),
        category_counts=category_counts,
        pricing=pricing,
        total_amount=total_amount,
    )


@bookings_bp.route("/bookings/confirm", methods=["POST"])
@login_required
@rate_limit("RATE_LIMIT_BOOKING", (15, 60))
def confirm_booking():
    db = current_app.extensions["db"]
    sns = current_app.extensions["sns"]
    booking_service = BookingService(
        db=db, sns=sns, max_seats=current_app.config["MAX_SEATS_PER_BOOKING"]
    )

    show_id = sanitize_text(request.form.get("show_id"), 60)
    raw_seats = sanitize_text(request.form.get("selected_seats"), 300)
    payment_method = sanitize_text(request.form.get("payment_method"), 40) or "Demo Card"
    seat_list = _parse_seats_input(raw_seats)

    try:
        booking = booking_service.create_booking(
            user=current_user,
            show_id=show_id,
            raw_seats=seat_list,
            payment_method=payment_method,
        )
    except (ValueError, SeatConflictError) as exc:
        flash(str(exc), "danger")
        return redirect(url_for("bookings.seat_selection", show_id=show_id))
    except DatabaseError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("main.cinemas"))

    flash("Booking confirmed! Your Movie Magic tickets are ready.", "success")
    return redirect(url_for("bookings.confirmation", booking_id=booking["booking_id"]))


@bookings_bp.route("/bookings/<booking_id>/confirmation")
@login_required
def confirmation(booking_id: str):
    db = current_app.extensions["db"]
    booking = db.get_booking(sanitize_text(booking_id, 60))
    if not booking:
        abort(404)
    if booking.get("user_id") != current_user.user_id and not current_user.is_admin:
        abort(403)

    return render_template("booking_confirmation.html", booking=booking)


@bookings_bp.route("/my-bookings")
@login_required
def my_bookings():
    db = current_app.extensions["db"]
    bookings = db.list_bookings_by_user(current_user.user_id)
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    upcoming = []
    previous = []
    cancelled = []
    for b in bookings:
        status = b.get("booking_status", "CONFIRMED")
        if status == "CANCELLED":
            cancelled.append(b)
        elif b.get("show_date", "") >= today_str:
            b["cancellable"] = True
            upcoming.append(b)
        else:
            b["cancellable"] = False
            previous.append(b)

    return render_template(
        "my_bookings.html",
        upcoming=upcoming,
        previous=previous,
        cancelled=cancelled,
        all_bookings=bookings,
    )


@bookings_bp.route("/dashboard")
@login_required
def dashboard():
    db = current_app.extensions["db"]
    bookings = db.list_bookings_by_user(current_user.user_id)
    confirmed = [b for b in bookings if b.get("booking_status") == "CONFIRMED"]
    total_spent = sum(float(b.get("total_amount", 0)) for b in confirmed)
    total_tickets = sum(int(b.get("ticket_count", 0)) for b in confirmed)

    return render_template(
        "dashboard.html",
        bookings=bookings[:5],
        total_bookings=len(bookings),
        confirmed_count=len(confirmed),
        total_tickets=total_tickets,
        total_spent=round(total_spent, 2),
    )


@bookings_bp.route("/bookings/<booking_id>/cancel", methods=["POST"])
@login_required
def cancel_booking(booking_id: str):
    db = current_app.extensions["db"]
    sns = current_app.extensions["sns"]
    booking_service = BookingService(db=db, sns=sns)

    try:
        booking_service.cancel_booking(
            booking_id=sanitize_text(booking_id, 60),
            user_id=current_user.user_id,
        )
        flash("Booking cancelled and seats have been released.", "info")
    except DatabaseError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("bookings.my_bookings"))
