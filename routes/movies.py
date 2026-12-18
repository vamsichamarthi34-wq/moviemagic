"""Movie search, filtering, and movie detail routes."""

from __future__ import annotations

from collections import defaultdict
from flask import Blueprint, abort, current_app, render_template, request

from models.schemas import normalize_pricing, sanitize_text

movies_bp = Blueprint("movies", __name__)


@movies_bp.route("/movies")
def catalog():
    db = current_app.extensions["db"]
    all_movies = db.list_movies()
    all_cinemas = db.list_cinemas()

    query_text = sanitize_text(request.args.get("q"), 100).lower()
    genre_filter = sanitize_text(request.args.get("genre"), 50)
    language_filter = sanitize_text(request.args.get("language"), 50)
    city_filter = sanitize_text(request.args.get("city"), 80)
    status_filter = sanitize_text(request.args.get("status"), 30)
    industry_filter = sanitize_text(request.args.get("industry"), 30)
    format_filter = sanitize_text(request.args.get("format"), 30)

    all_genres = sorted(
        {g.strip() for m in all_movies for g in m.get("genre", "").split(",") if g.strip()}
    )
    all_languages = sorted({m.get("language", "").strip() for m in all_movies if m.get("language")})
    all_cities = sorted({c.get("city", "").strip() for c in all_cinemas if c.get("city")})

    # If city is selected, resolve movie IDs showing in that city's cinemas via CinemaShowsIndex
    city_movie_ids = None
    if city_filter:
        city_cinemas = db.list_cinemas(city=city_filter)
        city_movie_ids = set()
        for cinema in city_cinemas:
            for show in db.list_shows_by_cinema(cinema["cinema_id"]):
                city_movie_ids.add(show["movie_id"])

    filtered = []
    for movie in all_movies:
        if status_filter and movie.get("status") != status_filter:
            continue
        if query_text:
            haystack = (
                f"{movie.get('title', '')} {movie.get('cast_crew', '')} "
                f"{movie.get('genre', '')} {movie.get('industry', '')}"
            ).lower()
            if query_text not in haystack:
                continue
        if genre_filter:
            movie_genres = [g.strip().lower() for g in movie.get("genre", "").split(",")]
            if genre_filter.lower() not in movie_genres:
                continue
        if language_filter and movie.get("language", "").lower() != language_filter.lower():
            continue
        if industry_filter:
            ind = (movie.get("industry") or "").lower()
            if industry_filter.lower() == "hollywood":
                if ind not in {"hollywood", "marvel"} and movie.get("language", "").lower() != "english":
                    continue
            elif ind != industry_filter.lower():
                continue
        if format_filter and format_filter.lower() not in (movie.get("formats") or "").lower():
            continue
        if city_movie_ids is not None and movie["movie_id"] not in city_movie_ids:
            continue
        filtered.append(movie)

    return render_template(
        "movies.html",
        movies=filtered,
        genres=all_genres,
        languages=all_languages,
        cities=all_cities,
        filters={
            "q": sanitize_text(request.args.get("q"), 100),
            "genre": genre_filter,
            "language": language_filter,
            "city": city_filter,
            "status": status_filter,
            "industry": industry_filter,
            "format": format_filter,
        },
    )


@movies_bp.route("/movies/<movie_id>")
def details(movie_id: str):
    db = current_app.extensions["db"]
    movie = db.get_movie(sanitize_text(movie_id, 60))
    if not movie:
        abort(404)

    selected_city = sanitize_text(request.args.get("city"), 80)
    selected_date = sanitize_text(request.args.get("date"), 20)

    all_cinemas = db.list_cinemas()
    cinemas_by_id = {c["cinema_id"]: c for c in all_cinemas}
    shows = db.list_shows_by_movie(movie["movie_id"])

    cities = sorted(
        {
            cinemas_by_id[s["cinema_id"]]["city"]
            for s in shows
            if s.get("cinema_id") in cinemas_by_id
        }
    )
    dates = sorted({s["show_date"] for s in shows if s.get("show_date")})

    if selected_city:
        shows = [
            s
            for s in shows
            if s.get("cinema_id") in cinemas_by_id
            and cinemas_by_id[s["cinema_id"]]["city"].lower() == selected_city.lower()
        ]
    if selected_date:
        shows = [s for s in shows if s.get("show_date") == selected_date]

    cinema_shows = defaultdict(list)
    for show in shows:
        if show["cinema_id"] in cinemas_by_id:
            show_copy = dict(show)
            show_copy["pricing"] = normalize_pricing(show.get("pricing"))
            cinema_shows[show["cinema_id"]].append(show_copy)

    theater_list = []
    for c_id, s_list in cinema_shows.items():
        s_list.sort(key=lambda s: (s.get("show_date", ""), s.get("show_time", "")))
        theater_list.append({"cinema": cinemas_by_id[c_id], "shows": s_list})

    return render_template(
        "movie_details.html",
        movie=movie,
        theater_list=theater_list,
        cities=cities,
        dates=dates,
        selected_city=selected_city,
        selected_date=selected_date,
    )
