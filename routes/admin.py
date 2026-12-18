"""Protected Admin Dashboard routes for managing movies, cinemas, shows, seats, and bookings."""

from __future__ import annotations

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for

from models.schemas import (
    DATE_RE,
    MOVIE_STATUSES,
    TOTAL_THEATER_SEATS,
    VALID_SEAT_CATEGORIES,
    build_seat_map,
    generate_id,
    normalize_pricing,
    sanitize_text,
    utc_now_iso,
    validate_safe_url,
)
from services.dynamodb_service import DatabaseError
from utils.security import admin_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("")
@admin_bp.route("/")
@admin_required
def dashboard():
    db = current_app.extensions["db"]
    users = db.list_users()
    movies = db.list_movies()
    cinemas = db.list_cinemas()
    shows = db.list_all_shows()
    bookings = db.list_all_bookings()

    confirmed_bookings = [b for b in bookings if b.get("booking_status") == "CONFIRMED"]
    total_tickets_sold = sum(int(b.get("ticket_count", 0)) for b in confirmed_bookings)
    demo_revenue = round(sum(float(b.get("total_amount", 0)) for b in confirmed_bookings), 2)

    stats = {
        "total_users": len(users),
        "total_movies": len(movies),
        "total_cinemas": len(cinemas),
        "total_shows": len(shows),
        "total_bookings": len(bookings),
        "confirmed_bookings": len(confirmed_bookings),
        "total_tickets_sold": total_tickets_sold,
        "demo_revenue": demo_revenue,
    }

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        recent_bookings=bookings[:8],
        movies=movies[:6],
    )


def _extract_movie_form():
    title = sanitize_text(request.form.get("title"), 150)
    genre = sanitize_text(request.form.get("genre"), 120)
    language = sanitize_text(request.form.get("language"), 60)
    duration = sanitize_text(request.form.get("duration"), 40)
    rating_raw = request.form.get("rating", "8.0")
    try:
        rating = max(0.0, min(10.0, round(float(rating_raw), 1)))
    except (TypeError, ValueError):
        rating = 8.0
    description = sanitize_text(request.form.get("description"), 1500)
    cast_crew = sanitize_text(request.form.get("cast_crew"), 400)
    trailer_url = sanitize_text(request.form.get("trailer_url"), 300)
    poster_url = sanitize_text(request.form.get("poster_url"), 300) or "/static/images/posters/poster_01.svg"
    release_date = sanitize_text(request.form.get("release_date"), 20)
    status = sanitize_text(request.form.get("status"), 20)
    if status not in MOVIE_STATUSES:
        status = "now_showing"

    return {
        "title": title,
        "genre": genre,
        "language": language,
        "duration": duration,
        "rating": rating,
        "description": description,
        "cast_crew": cast_crew,
        "trailer_url": trailer_url,
        "poster_url": poster_url,
        "release_date": release_date,
        "status": status,
        "is_trending": bool(request.form.get("is_trending")),
        "is_recommended": bool(request.form.get("is_recommended")),
    }


@admin_bp.route("/movies", methods=["GET", "POST"])
@admin_required
def manage_movies():
    db = current_app.extensions["db"]

    if request.method == "POST":
        data = _extract_movie_form()
        if not data["title"] or not data["genre"] or not data["language"] or not data["duration"]:
            flash("Title, genre, language, and duration are required.", "danger")
        elif not validate_safe_url(data["poster_url"]) or not validate_safe_url(data["trailer_url"], allow_relative=False):
            flash("Please provide valid http/https or /static/ URLs for poster and trailer.", "danger")
        elif not DATE_RE.match(data["release_date"]):
            flash("Release date must use YYYY-MM-DD format.", "danger")
        else:
            data["movie_id"] = generate_id("mov")
            data["created_at"] = utc_now_iso()
            db.create_movie(data)
            flash(f"Movie '{data['title']}' added successfully.", "success")
            return redirect(url_for("admin.manage_movies"))

    movies = db.list_movies()
    return render_template("admin/movies.html", movies=movies)


@admin_bp.route("/movies/<movie_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_movie(movie_id: str):
    db = current_app.extensions["db"]
    movie = db.get_movie(sanitize_text(movie_id, 60))
    if not movie:
        abort(404)

    if request.method == "POST":
        data = _extract_movie_form()
        if not data["title"] or not data["genre"] or not data["language"]:
            flash("Title, genre, and language are required.", "danger")
        elif not validate_safe_url(data["poster_url"]) or not validate_safe_url(data["trailer_url"], allow_relative=False):
            flash("Invalid poster or trailer URL.", "danger")
        else:
            db.update_movie(movie["movie_id"], data)
            flash(f"Updated '{data['title']}'.", "success")
            return redirect(url_for("admin.manage_movies"))

    return render_template("admin/edit_movie.html", movie=movie)


@admin_bp.route("/movies/<movie_id>/delete", methods=["POST"])
@admin_required
def delete_movie(movie_id: str):
    db = current_app.extensions["db"]
    if db.delete_movie(sanitize_text(movie_id, 60)):
        flash("Movie deleted successfully.", "info")
    else:
        flash("Movie not found.", "warning")
    return redirect(url_for("admin.manage_movies"))


@admin_bp.route("/cinemas", methods=["GET", "POST"])
@admin_required
def manage_cinemas():
    db = current_app.extensions["db"]

    if request.method == "POST":
        cinema_name = sanitize_text(request.form.get("cinema_name"), 120)
        city = sanitize_text(request.form.get("city"), 80)
        address = sanitize_text(request.form.get("address"), 250)
        amenities = sanitize_text(request.form.get("amenities"), 200) or "Dolby Atmos, 4K Laser, Recliner Lounge"
        poster_url = sanitize_text(request.form.get("poster_url"), 300) or "/static/images/cinemas/cinema_01.svg"
        if not cinema_name or not city or not address:
            flash("Cinema name, city, and address are required.", "danger")
        elif not validate_safe_url(poster_url):
            flash("Invalid cinema poster URL.", "danger")
        else:
            db.create_cinema(
                {
                    "cinema_id": generate_id("cin"),
                    "cinema_name": cinema_name,
                    "city": city,
                    "address": address,
                    "amenities": amenities,
                    "poster_url": poster_url,
                    "created_at": utc_now_iso(),
                }
            )
            flash(f"Cinema '{cinema_name}' in {city} added.", "success")
            return redirect(url_for("admin.manage_cinemas"))

    cinemas = db.list_cinemas()
    return render_template("admin/cinemas.html", cinemas=cinemas)


@admin_bp.route("/cinemas/<cinema_id>/delete", methods=["POST"])
@admin_required
def delete_cinema(cinema_id: str):
    db = current_app.extensions["db"]
    if db.delete_cinema(sanitize_text(cinema_id, 60)):
        flash("Cinema removed.", "info")
    else:
        flash("Cinema not found.", "warning")
    return redirect(url_for("admin.manage_cinemas"))


@admin_bp.route("/shows", methods=["GET", "POST"])
@admin_required
def manage_shows():
    db = current_app.extensions["db"]
    movies = db.list_movies()
    cinemas = db.list_cinemas()
    movies_by_id = {m["movie_id"]: m for m in movies}
    cinemas_by_id = {c["cinema_id"]: c for c in cinemas}

    if request.method == "POST":
        movie_id = sanitize_text(request.form.get("movie_id"), 60)
        cinema_id = sanitize_text(request.form.get("cinema_id"), 60)
        show_date = sanitize_text(request.form.get("show_date"), 20)
        show_time = sanitize_text(request.form.get("show_time"), 20)
        screen_name = sanitize_text(request.form.get("screen_name"), 40) or "Audi 1 - IMAX"

        pricing = normalize_pricing(
            {
                "Silver": request.form.get("price_silver"),
                "Gold": request.form.get("price_gold"),
                "Platinum": request.form.get("price_platinum"),
            }
        )

        if movie_id not in movies_by_id or cinema_id not in cinemas_by_id:
            flash("Please choose a valid movie and cinema.", "danger")
        elif not DATE_RE.match(show_date) or not show_time:
            flash("Valid show date (YYYY-MM-DD) and showtime are required.", "danger")
        else:
            db.create_show(
                {
                    "show_id": generate_id("shw"),
                    "movie_id": movie_id,
                    "cinema_id": cinema_id,
                    "show_date": show_date,
                    "show_time": show_time,
                    "screen_name": screen_name,
                    "seat_capacity": TOTAL_THEATER_SEATS,
                    "available_seats": TOTAL_THEATER_SEATS,
                    "booked_seats": [],
                    "blocked_seats": [],
                    "seat_version": 1,
                    "pricing": pricing,
                    "created_at": utc_now_iso(),
                }
            )
            flash("Showtime scheduled successfully.", "success")
            return redirect(url_for("admin.manage_shows"))

    shows = db.list_all_shows()
    return render_template(
        "admin/shows.html",
        shows=shows,
        movies=movies,
        cinemas=cinemas,
        movies_by_id=movies_by_id,
        cinemas_by_id=cinemas_by_id,
    )


@admin_bp.route("/shows/<show_id>/seats", methods=["GET", "POST"])
@admin_required
def manage_show_seats(show_id: str):
    db = current_app.extensions["db"]
    show = db.get_show(sanitize_text(show_id, 60))
    if not show:
        abort(404)

    movie = db.get_movie(show["movie_id"])
    cinema = db.get_cinema(show["cinema_id"])

    if request.method == "POST":
        raw_blocked = sanitize_text(request.form.get("blocked_seats"), 500)
        requested = [
            s.strip().upper()
            for s in raw_blocked.split(",")
            if s.strip().upper() in VALID_SEAT_CATEGORIES
        ]
        try:
            db.update_show_blocked_seats(show["show_id"], requested)
            flash("Seat availability updated successfully.", "success")
        except DatabaseError as exc:
            flash(str(exc), "danger")
        return redirect(url_for("admin.manage_show_seats", show_id=show["show_id"]))

    show_copy = dict(show)
    show_copy["pricing"] = normalize_pricing(show.get("pricing"))
    seat_rows = build_seat_map(show_copy)
    return render_template(
        "admin/manage_seats.html",
        show=show_copy,
        movie=movie,
        cinema=cinema,
        seat_rows=seat_rows,
    )


@admin_bp.route("/shows/<show_id>/delete", methods=["POST"])
@admin_required
def delete_show(show_id: str):
    db = current_app.extensions["db"]
    if db.delete_show(sanitize_text(show_id, 60)):
        flash("Showtime removed.", "info")
    else:
        flash("Showtime not found.", "warning")
    return redirect(url_for("admin.manage_shows"))


@admin_bp.route("/bookings")
@admin_required
def view_bookings():
    db = current_app.extensions["db"]
    bookings = db.list_all_bookings()
    return render_template("admin/bookings.html", bookings=bookings)
