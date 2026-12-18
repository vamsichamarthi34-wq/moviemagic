"""Comprehensive test suite covering auth, search, seat locking, concurrency, SNS, admin, and security."""

from __future__ import annotations

import re
import sys
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402
from config import TestingConfig  # noqa: E402
from models.schemas import AuthUser  # noqa: E402
from scripts.seed_data import seed_database  # noqa: E402
from services.booking_service import BookingService  # noqa: E402
from services.dynamodb_service import DynamoDBAdapter, SeatConflictError  # noqa: E402
from services.sns_service import SNSService  # noqa: E402
from utils.security import rate_limiter  # noqa: E402


@pytest.fixture()
def app_and_client(tmp_path):
    rate_limiter.reset()

    class TempTestConfig(TestingConfig):
        LOCAL_DB_PATH = str(tmp_path / "test_db.json")
        SNS_LOCAL_OUTBOX_PATH = str(tmp_path / "sns_outbox.log")

    app = create_app(TempTestConfig)
    seed_database(app.extensions["db"])
    client = app.test_client()
    return app, client


def _extract_csrf(html_bytes: bytes) -> str:
    match = re.search(rb'name="csrf_token"\s+value="([^"]+)"', html_bytes)
    assert match, "CSRF token not found in HTML response"
    return match.group(1).decode("utf-8")


def _login(client, email: str, password: str):
    page = client.get("/login")
    token = _extract_csrf(page.data)
    return client.post(
        "/login",
        data={"csrf_token": token, "email": email, "password": password},
        follow_redirects=True,
    )


def test_homepage_and_health_check(app_and_client):
    _app, client = app_and_client
    res = client.get("/")
    assert res.status_code == 200
    assert b"MOVIE MAGIC" in res.data
    assert b"Your Movie. Your Moment. Your Magic." in res.data
    assert b"Now Showing" in res.data
    assert b"Coming Soon" in res.data
    assert b"Trending Movies" in res.data
    assert b"Special Offers" in res.data

    health = client.get("/health")
    assert health.status_code == 200
    assert health.get_json()["status"] == "ok"


def test_user_registration_duplicate_email_and_password_hashing(app_and_client):
    app, client = app_and_client
    reg_page = client.get("/register")
    csrf = _extract_csrf(reg_page.data)

    # Weak password rejected
    bad_pw = client.post(
        "/register",
        data={
            "csrf_token": csrf,
            "name": "Test User",
            "email": "newuser@example.com",
            "phone": "+1 555 900 1234",
            "password": "weak",
            "confirm_password": "weak",
        },
    )
    assert bad_pw.status_code == 400

    # Valid registration
    ok = client.post(
        "/register",
        data={
            "csrf_token": csrf,
            "name": "Jane Cinema",
            "email": "jane@example.com",
            "phone": "+1 555 900 1234",
            "password": "StrongPass@2026",
            "confirm_password": "StrongPass@2026",
        },
        follow_redirects=True,
    )
    assert ok.status_code == 200
    assert b"Welcome to MOVIE MAGIC" in ok.data

    # Verify password is hashed, never plain-text
    stored = app.extensions["db"].get_user_by_email("jane@example.com")
    assert stored is not None
    assert stored["password_hash"] != "StrongPass@2026"
    assert ":" in stored["password_hash"]

    # Logout then try duplicate email registration
    csrf_out = _extract_csrf(ok.data)
    client.post("/logout", data={"csrf_token": csrf_out}, follow_redirects=True)

    reg_page2 = client.get("/register")
    csrf2 = _extract_csrf(reg_page2.data)
    dup = client.post(
        "/register",
        data={
            "csrf_token": csrf2,
            "name": "Jane Duplicate",
            "email": "jane@example.com",
            "phone": "+1 555 900 9999",
            "password": "StrongPass@2026",
            "confirm_password": "StrongPass@2026",
        },
    )
    assert dup.status_code == 409
    assert b"already exists" in dup.data


def test_login_logout_and_rate_limiting(app_and_client):
    _app, client = app_and_client
    # Bad login
    page = client.get("/login")
    csrf = _extract_csrf(page.data)
    bad = client.post(
        "/login",
        data={"csrf_token": csrf, "email": "alex@moviemagic.demo", "password": "WrongPassword1"},
    )
    assert bad.status_code == 401

    # Valid login
    good = _login(client, "alex@moviemagic.demo", "MovieUser@2026")
    assert good.status_code == 200
    assert b"Welcome back" in good.data

    # Logout
    csrf_out = _extract_csrf(good.data)
    out = client.post("/logout", data={"csrf_token": csrf_out}, follow_redirects=True)
    assert out.status_code == 200
    assert b"signed out safely" in out.data

    # Trigger rate limit (>10 POST attempts to /login within 60s)
    rate_limiter.reset()
    last_status = None
    for _ in range(11):
        p = client.get("/login")
        t = _extract_csrf(p.data)
        resp = client.post("/login", data={"csrf_token": t, "email": "x@y.com", "password": "bad"})
        last_status = resp.status_code
    assert last_status == 429


def test_movie_search_filtering_and_cinema_selection(app_and_client):
    _app, client = app_and_client

    # Search by Avatar / Hollywood movie
    res_q = client.get("/movies?q=Avatar")
    assert res_q.status_code == 200
    assert b"Avatar: Fire and Ash" in res_q.data
    assert b"Pushpa 2" not in res_q.data

    # Filter by Marvel industry
    res_marvel = client.get("/movies?industry=Marvel")
    assert res_marvel.status_code == 200
    assert b"Avengers: Doomsday" in res_marvel.data

    # Filter by Indian language
    res_lang = client.get("/movies?language=Telugu")
    assert res_lang.status_code == 200
    assert b"Pushpa 2: The Rule" in res_lang.data

    # Filter by city
    res_city = client.get("/movies?city=Hyderabad")
    assert res_city.status_code == 200

    # Movie details
    detail = client.get("/movies/mov_avatar_01")
    assert detail.status_code == 200
    assert b"James Cameron" in detail.data

    # Cinema selection page
    cin = client.get("/cinemas?city=Hyderabad")
    assert cin.status_code == 200
    assert b"AMB Cinemas" in cin.data


def test_full_booking_flow_ownership_and_cancellation(app_and_client):
    app, client = app_and_client
    db = app.extensions["db"]
    shows = db.list_all_shows()
    show = shows[0]
    show_id = show["show_id"]
    initial_avail = show["available_seats"]

    # Unauthenticated checkout redirects to login
    seat_page = client.get(f"/shows/{show_id}/seats")
    assert seat_page.status_code == 200
    csrf_anon = _extract_csrf(seat_page.data)
    anon_checkout = client.post(
        "/bookings/checkout",
        data={"csrf_token": csrf_anon, "show_id": show_id, "selected_seats": "A1,A2"},
    )
    assert anon_checkout.status_code == 302

    # Login as demo user
    _login(client, "alex@moviemagic.demo", "MovieUser@2026")
    seat_page = client.get(f"/shows/{show_id}/seats")
    csrf = _extract_csrf(seat_page.data)

    # Checkout review
    checkout = client.post(
        "/bookings/checkout",
        data={"csrf_token": csrf, "show_id": show_id, "selected_seats": "A1,G2"},
    )
    assert checkout.status_code == 200
    # Silver (₹180) + Platinum (₹450) = ₹630.00
    assert "₹630.00".encode("utf-8") in checkout.data
    csrf_confirm = _extract_csrf(checkout.data)

    # Confirm booking
    confirm = client.post(
        "/bookings/confirm",
        data={
            "csrf_token": csrf_confirm,
            "show_id": show_id,
            "selected_seats": "A1,G2",
            "payment_method": "Demo Card",
        },
        follow_redirects=True,
    )
    assert confirm.status_code == 200
    assert b"Booking Confirmed!" in confirm.data

    bookings = db.list_bookings_by_user("usr_demo_01")
    assert len(bookings) == 1
    booking = bookings[0]
    assert booking["total_amount"] == 630.0
    assert booking["selected_seats"] == ["A1", "G2"]

    updated_show = db.get_show(show_id)
    assert "A1" in updated_show["booked_seats"]
    assert "G2" in updated_show["booked_seats"]
    assert updated_show["available_seats"] == initial_avail - 2

    # Double-booking same seat is rejected
    seat_page2 = client.get(f"/shows/{show_id}/seats")
    csrf2 = _extract_csrf(seat_page2.data)
    dup_confirm = client.post(
        "/bookings/confirm",
        data={"csrf_token": csrf2, "show_id": show_id, "selected_seats": "A1"},
        follow_redirects=True,
    )
    assert b"already booked" in dup_confirm.data

    # Another user cannot view or cancel Alex's booking
    csrf_out = _extract_csrf(dup_confirm.data)
    client.post("/logout", data={"csrf_token": csrf_out})
    reg = client.get("/register")
    reg_csrf = _extract_csrf(reg.data)
    client.post(
        "/register",
        data={
            "csrf_token": reg_csrf,
            "name": "Other User",
            "email": "other@example.com",
            "phone": "+1 555 111 2222",
            "password": "OtherUser@2026",
            "confirm_password": "OtherUser@2026",
        },
    )
    forbidden_view = client.get(f"/bookings/{booking['booking_id']}/confirmation")
    assert forbidden_view.status_code == 403

    # Log back in as Alex and cancel booking
    out2 = client.get("/my-bookings")
    csrf_out2 = _extract_csrf(out2.data)
    client.post("/logout", data={"csrf_token": csrf_out2})
    _login(client, "alex@moviemagic.demo", "MovieUser@2026")
    my_b = client.get("/my-bookings")
    assert booking["booking_id"].encode() in my_b.data
    cancel_csrf = _extract_csrf(my_b.data)
    cancel_res = client.post(
        f"/bookings/{booking['booking_id']}/cancel",
        data={"csrf_token": cancel_csrf},
        follow_redirects=True,
    )
    assert cancel_res.status_code == 200
    assert b"seats have been released" in cancel_res.data

    released_show = db.get_show(show_id)
    assert "A1" not in released_show["booked_seats"]
    assert released_show["available_seats"] == initial_avail


def test_concurrent_double_booking_prevention(app_and_client):
    app, _client = app_and_client
    db = app.extensions["db"]
    sns = app.extensions["sns"]
    show_id = db.list_all_shows()[0]["show_id"]

    user_a = AuthUser(db.get_user_by_email("alex@moviemagic.demo"))
    user_b = AuthUser(db.get_user_by_email("admin@moviemagic.demo"))

    results = []
    errors = []
    barrier = threading.Barrier(2)

    def attempt(user):
        svc = BookingService(db=db, sns=sns)
        barrier.wait()
        try:
            b = svc.create_booking(user=user, show_id=show_id, raw_seats=["E5", "E6"])
            results.append(b["booking_id"])
        except SeatConflictError as exc:
            errors.append(str(exc))

    t1 = threading.Thread(target=attempt, args=(user_a,))
    t2 = threading.Thread(target=attempt, args=(user_b,))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert len(results) == 1, "Exactly one concurrent booking must succeed"
    assert len(errors) == 1, "Second concurrent booking must fail with SeatConflictError"


def test_sns_notification_success_and_honest_failure(tmp_path):
    booking = {
        "booking_id": "MM-20261215-TEST01",
        "user_name": "Alex",
        "user_email": "alex@moviemagic.demo",
        "movie_title": "Solaris Echo",
        "cinema_name": "Movie Magic IMAX",
        "city": "New York",
        "show_date": "2026-12-20",
        "show_time": "07:00 PM",
        "selected_seats": ["E1", "E2"],
        "ticket_count": 2,
        "total_amount": 36.0,
        "booking_status": "CONFIRMED",
        "created_at": "2026-12-15T10:00:00Z",
    }

    # Mocked AWS SNS success
    with patch("services.sns_service.boto3.client") as mock_boto:
        mock_client = MagicMock()
        mock_client.publish.return_value = {"MessageId": "sns-msg-12345"}
        mock_boto.return_value = mock_client

        sns = SNSService(
            enabled=True,
            topic_arn="arn:aws:sns:us-east-1:999888777666:MovieMagicBookingNotifications",
            local_outbox_path=str(tmp_path / "outbox.log"),
        )
        res = sns.send_booking_notification(booking)
        assert res["notified"] is True
        assert res["status"] == "sent"
        assert res["message_id"] == "sns-msg-12345"

        # Simulated AWS SNS failure -> honestly reports notified=False
        mock_client.publish.side_effect = ClientError(
            {"Error": {"Code": "AuthorizationError", "Message": "Denied"}}, "Publish"
        )
        fail_res = sns.send_booking_notification(booking)
        assert fail_res["notified"] is False
        assert fail_res["status"] == "failed"


def test_dynamodb_adapter_transaction_mock():
    with patch("services.dynamodb_service.boto3.resource") as mock_res, patch(
        "services.dynamodb_service.boto3.client"
    ) as mock_cli:
        mock_table = MagicMock()
        mock_table.get_item.return_value = {
            "Item": {
                "show_id": "shw_1",
                "seat_version": 1,
                "booked_seats": [],
                "blocked_seats": [],
                "available_seats": 96,
            }
        }
        mock_res.return_value.Table.return_value = mock_table
        mock_client_inst = MagicMock()
        mock_cli.return_value = mock_client_inst

        adapter = DynamoDBAdapter(region_name="us-east-1")
        adapter.reserve_seats_and_create_booking(
            show_id="shw_1",
            expected_version=1,
            seats_to_book=["C4"],
            booking={"booking_id": "MM-1", "show_id": "shw_1", "total_amount": 12.0},
        )
        mock_client_inst.transact_write_items.assert_called_once()


def test_admin_authorization_and_crud(app_and_client):
    app, client = app_and_client

    # Normal user blocked from /admin
    _login(client, "alex@moviemagic.demo", "MovieUser@2026")
    resp = client.get("/admin")
    assert resp.status_code == 403

    # Logout and login as Admin
    csrf_out = _extract_csrf(client.get("/").data)
    client.post("/logout", data={"csrf_token": csrf_out})
    _login(client, "admin@moviemagic.demo", "AdminMagic@2026")

    dash = client.get("/admin")
    assert dash.status_code == 200
    assert b"Movie Magic Operations" in dash.data

    # Add a movie as Admin
    movies_page = client.get("/admin/movies")
    csrf_m = _extract_csrf(movies_page.data)
    add_res = client.post(
        "/admin/movies",
        data={
            "csrf_token": csrf_m,
            "title": "Admin Test Premiere",
            "genre": "Action",
            "language": "English",
            "duration": "2h 00m",
            "rating": "8.9",
            "release_date": "2026-12-25",
            "status": "now_showing",
            "poster_url": "/static/images/posters/poster_01.svg",
            "description": "Created via admin test.",
        },
        follow_redirects=True,
    )
    assert add_res.status_code == 200
    assert b"Admin Test Premiere" in add_res.data


def test_csrf_and_invalid_input_handling(app_and_client):
    _app, client = app_and_client
    # POST without CSRF token must return 400
    res = client.post("/login", data={"email": "alex@moviemagic.demo", "password": "MovieUser@2026"})
    assert res.status_code == 400
