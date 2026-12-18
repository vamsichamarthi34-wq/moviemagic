"""Public main routes: homepage, cinema selection, about, contact, health check."""

from __future__ import annotations

from collections import defaultdict
from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for

from models.schemas import normalize_pricing, sanitize_text

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    db = current_app.extensions["db"]
    all_movies = db.list_movies()
    cinemas = db.list_cinemas()
    cities = sorted({c["city"] for c in cinemas if c.get("city")})
    genres = sorted({g.strip() for m in all_movies for g in m.get("genre", "").split(",") if g.strip()})
    languages = sorted({m.get("language", "").strip() for m in all_movies if m.get("language")})

    selected_city = sanitize_text(request.args.get("city"), 80)
    visible_cinemas = (
        [c for c in cinemas if c.get("city", "").lower() == selected_city.lower()]
        if selected_city
        else cinemas
    )

    now_showing = [m for m in all_movies if m.get("status") == "now_showing"]
    coming_soon = [m for m in all_movies if m.get("status") == "coming_soon"]
    trending = [m for m in all_movies if m.get("is_trending")] or now_showing[:4]
    recommended = [m for m in all_movies if m.get("is_recommended")] or now_showing[1:5]
    indian_movies = [m for m in now_showing if m.get("industry") == "Indian" or m.get("language") in {"Telugu", "Hindi", "Tamil", "Kannada", "Malayalam"}]
    hollywood_marvel = [m for m in now_showing if m.get("industry") in {"Hollywood", "Marvel"} or m.get("language") == "English"]
    featured_movies = (trending[:4] or now_showing[:4] or all_movies[:4])

    offers = [
        {
            "badge": "STUDENT MAGIC",
            "title": "20% Off Weekday Matinees",
            "desc": "Valid on Silver & Gold seats Monday through Thursday before 4:00 PM (Demo Promo).",
            "code": "MAGIC20",
            "accent": "gold",
        },
        {
            "badge": "PLATINUM LOUNGE",
            "title": "Complimentary Gourmet Popcorn",
            "desc": "Book 2 or more Platinum recliner tickets for Friday–Sunday prime evening shows.",
            "code": "PLATINUMVIP",
            "accent": "red",
        },
        {
            "badge": "GROUP PREMIERE",
            "title": "Buy 4 Tickets, Save ₹250",
            "desc": "Gather your squad for IMAX & Dolby Atmos blockbusters across all partner cinemas.",
            "code": "SQUAD250",
            "accent": "navy",
        },
    ]

    return render_template(
        "index.html",
        featured_movies=featured_movies,
        now_showing=now_showing,
        coming_soon=coming_soon,
        trending=trending,
        recommended=recommended,
        indian_movies=indian_movies,
        hollywood_marvel=hollywood_marvel,
        cinemas=visible_cinemas,
        cities=cities,
        languages=languages,
        genres=genres,
        selected_city=selected_city,
        offers=offers,
    )


@main_bp.route("/cinemas")
def cinemas():
    """Interactive Cinema & Show Selection page."""
    db = current_app.extensions["db"]
    all_cinemas = db.list_cinemas()
    cities = sorted({c["city"] for c in all_cinemas if c.get("city")})
    selected_city = sanitize_text(request.args.get("city"), 80)
    selected_cinema_id = sanitize_text(request.args.get("cinema_id"), 60)
    selected_movie_id = sanitize_text(request.args.get("movie_id"), 60)
    selected_date = sanitize_text(request.args.get("date"), 20)

    filtered_cinemas = (
        [c for c in all_cinemas if c["city"].lower() == selected_city.lower()]
        if selected_city
        else all_cinemas
    )
    all_movies = db.list_movies(status="now_showing")
    movies_by_id = {m["movie_id"]: m for m in db.list_movies()}
    cinemas_by_id = {c["cinema_id"]: c for c in all_cinemas}

    # Fetch shows efficiently using indexed queries
    shows = []
    if selected_cinema_id and selected_cinema_id in cinemas_by_id:
        shows = db.list_shows_by_cinema(selected_cinema_id, show_date=selected_date or None)
    elif selected_movie_id and selected_movie_id in movies_by_id:
        shows = db.list_shows_by_movie(selected_movie_id, show_date=selected_date or None)
        if selected_city:
            allowed_cinema_ids = {c["cinema_id"] for c in filtered_cinemas}
            shows = [s for s in shows if s["cinema_id"] in allowed_cinema_ids]
    else:
        for cinema in filtered_cinemas:
            shows.extend(db.list_shows_by_cinema(cinema["cinema_id"], show_date=selected_date or None))

    if selected_movie_id:
        shows = [s for s in shows if s.get("movie_id") == selected_movie_id]

    available_dates = sorted({s["show_date"] for s in shows if s.get("show_date")})

    # Group shows by (cinema, movie, date) for clear UI presentation
    grouped = defaultdict(list)
    for show in shows:
        cinema = cinemas_by_id.get(show["cinema_id"])
        movie = movies_by_id.get(show["movie_id"])
        if not cinema or not movie:
            continue
        show_copy = dict(show)
        show_copy["pricing"] = normalize_pricing(show.get("pricing"))
        grouped[(cinema["cinema_id"], movie["movie_id"])].append(show_copy)

    schedule_cards = []
    for (c_id, m_id), show_list in grouped.items():
        show_list.sort(key=lambda s: (s.get("show_date", ""), s.get("show_time", "")))
        schedule_cards.append(
            {
                "cinema": cinemas_by_id[c_id],
                "movie": movies_by_id[m_id],
                "shows": show_list,
            }
        )

    return render_template(
        "cinemas.html",
        cities=cities,
        cinemas=filtered_cinemas,
        all_movies=all_movies,
        available_dates=available_dates,
        schedule_cards=schedule_cards,
        selected_city=selected_city,
        selected_cinema_id=selected_cinema_id,
        selected_movie_id=selected_movie_id,
        selected_date=selected_date,
        default_pricing=current_app.config["DEFAULT_SEAT_PRICING"],
    )


@main_bp.route("/about")
def about():
    return render_template("about.html")


@main_bp.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        name = sanitize_text(request.form.get("name"), 100)
        email = sanitize_text(request.form.get("email"), 120)
        message = sanitize_text(request.form.get("message"), 1000)
        if not name or not email or not message:
            flash("Please complete all required fields.", "warning")
        else:
            flash(
                "Thank you for reaching out! Your message has been recorded in this academic demo environment.",
                "success",
            )
            return redirect(url_for("main.contact"))
    return render_template("contact.html")


@main_bp.route("/health")
def health():
    db = current_app.extensions["db"]
    return jsonify(
        {
            "status": "ok",
            "app": current_app.config["APP_NAME"],
            "db_backend": db.backend_name,
            "sns_enabled": current_app.config["SNS_ENABLED"],
        }
    )
