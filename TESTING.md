# MOVIE MAGIC — Testing Procedures & Verification Matrix

This document defines the automated and manual test cases for **MOVIE MAGIC – Smart Movie Ticket Booking System**.

## 1. Running Automated Tests

```bash
cd movie_magic
pytest -v
```

The automated test suite ([`tests/test_movie_magic.py`](tests/test_movie_magic.py)) runs against an isolated temporary local database adapter and mocked AWS Boto3 clients so every feature can be verified offline without mutating production data.

## 2. Test Case Matrix & Expected Results

| TC ID | Feature | Test Scenario | Expected Result | Automated Coverage |
|---|---|---|---|---|
| TC-01 | User Registration | Register with valid name, email, phone, and strong password | User created with Werkzeug password hash (`scrypt`/`pbkdf2`); plain-text password never stored; user logged in | `test_user_registration_duplicate_email_and_password_hashing` |
| TC-02 | Duplicate Email Prevention | Attempt to register again with an existing email | HTTP 409 Conflict; warning shown; duplicate user rejected atomically | `test_user_registration_duplicate_email_and_password_hashing` |
| TC-03 | Login & Logout | Sign in with valid/invalid credentials and sign out | Invalid returns HTTP 401; valid creates Flask-Login session; logout clears session | `test_login_logout_and_rate_limiting` |
| TC-04 | Login Rate Limiting | Send >10 failed POST login attempts within 60 seconds | HTTP 429 Too Many Requests rendered safely | `test_login_logout_and_rate_limiting` |
| TC-05 | Movie Search | Search movies by title (`?q=Solaris`) | Only matching movies returned | `test_movie_search_filtering_and_cinema_selection` |
| TC-06 | Movie Filtering | Filter by genre, language, city, and release status | Catalog filters accurately using city-cinema-show relationships | `test_movie_search_filtering_and_cinema_selection` |
| TC-07 | Cinema & Showtime Selection | Filter `/cinemas` by city and choose a showtime | Available showtimes and Silver/Gold/Platinum prices displayed | `test_movie_search_filtering_and_cinema_selection` |
| TC-08 | Seat Selection & Pricing | Select mixed Silver + Platinum seats and review checkout | Server-side calculation matches tier prices ($12 + $25 = $37.00); client cannot alter price | `test_full_booking_flow_ownership_and_cancellation` |
| TC-09 | Double Booking Prevention (Sequential) | Attempt to book an already booked seat | Rejected with conflict error; original booking untouched | `test_full_booking_flow_ownership_and_cancellation` |
| TC-10 | Double Booking Prevention (Concurrent) | Two threads simultaneously book `E5,E6` for same show | Exactly 1 succeeds; second fails with `SeatConflictError` | `test_concurrent_double_booking_prevention` |
| TC-11 | DynamoDB Transaction Integration | Reserve seats via `DynamoDBAdapter` | `client.transact_write_items` invoked with `seat_version` condition | `test_dynamodb_adapter_transaction_mock` |
| TC-12 | AWS SNS Notification | Dispatch confirmation via `SNSService` (success & error) | Returns `notified=True` + `MessageId` on success; `notified=False` on AWS error | `test_sns_notification_success_and_honest_failure` |
| TC-13 | User Booking History & Isolation | User A tries to view User B's booking confirmation | HTTP 403 Forbidden; users only access their own bookings | `test_full_booking_flow_ownership_and_cancellation` |
| TC-14 | Booking Cancellation | Cancel upcoming confirmed booking on `/my-bookings` | Booking marked `CANCELLED` and seats returned to available pool | `test_full_booking_flow_ownership_and_cancellation` |
| TC-15 | Admin Authorization & CRUD | Non-admin visits `/admin`; admin visits `/admin` & adds movie | Non-admin receives HTTP 403; admin creates/edits/deletes movies & shows | `test_admin_authorization_and_crud` |
| TC-16 | CSRF & Input Validation | Submit POST without CSRF token; submit weak password | HTTP 400 Bad Request on missing CSRF; validation errors on weak password | `test_csrf_and_invalid_input_handling` |
