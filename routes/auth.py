"""Authentication routes: registration, login, logout, duplicate email prevention."""

from __future__ import annotations

from urllib.parse import urlparse

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from models.schemas import (
    AuthUser,
    generate_id,
    sanitize_text,
    utc_now_iso,
    validate_email,
    validate_password_strength,
    validate_phone,
)
from services.dynamodb_service import DatabaseError, DuplicateEmailError
from utils.security import rate_limit

auth_bp = Blueprint("auth", __name__)


def _is_safe_next_url(target: str) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith("/")


@auth_bp.route("/register", methods=["GET", "POST"])
@rate_limit("RATE_LIMIT_REGISTER", (6, 60))
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))

    form_data = {"name": "", "email": "", "phone": ""}

    if request.method == "POST":
        name = sanitize_text(request.form.get("name"), 100)
        email = sanitize_text(request.form.get("email"), 254).lower()
        phone = sanitize_text(request.form.get("phone"), 20)
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        form_data = {"name": name, "email": email, "phone": phone}

        errors = []
        if len(name) < 2:
            errors.append("Full name must be at least 2 characters.")
        if not validate_email(email):
            errors.append("Please enter a valid email address.")
        if not validate_phone(phone):
            errors.append("Please enter a valid phone number (7–15 digits).")

        pw_error = validate_password_strength(password)
        if pw_error:
            errors.append(pw_error)
        if password != confirm_password:
            errors.append("Passwords do not match.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("register.html", form_data=form_data), 400

        db = current_app.extensions["db"]
        user_record = {
            "user_id": generate_id("usr"),
            "name": name,
            "email": email,
            "phone": phone,
            "password_hash": generate_password_hash(password),
            "role": "user",
            "created_at": utc_now_iso(),
        }
        try:
            created = db.create_user(user_record)
        except DuplicateEmailError:
            flash("An account with this email address already exists. Please sign in.", "warning")
            return render_template("register.html", form_data=form_data), 409
        except DatabaseError as exc:
            flash(str(exc), "danger")
            return render_template("register.html", form_data=form_data), 500

        login_user(AuthUser(created))
        flash(f"Welcome to MOVIE MAGIC, {created['name']}! Your account is ready.", "success")
        return redirect(url_for("main.index"))

    return render_template("register.html", form_data=form_data)


@auth_bp.route("/login", methods=["GET", "POST"])
@rate_limit("RATE_LIMIT_LOGIN", (10, 60))
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))

    email_val = ""
    if request.method == "POST":
        email = sanitize_text(request.form.get("email"), 254).lower()
        password = request.form.get("password") or ""
        remember = bool(request.form.get("remember"))
        email_val = email

        if not validate_email(email) or not password:
            flash("Please provide a valid email address and password.", "danger")
            return render_template("login.html", email=email_val), 400

        db = current_app.extensions["db"]
        user_record = db.get_user_by_email(email)
        if not user_record or not check_password_hash(user_record.get("password_hash", ""), password):
            flash("Invalid email or password.", "danger")
            return render_template("login.html", email=email_val), 401

        auth_user = AuthUser(user_record)
        login_user(auth_user, remember=remember)
        flash(f"Welcome back, {auth_user.name}!", "success")

        next_url = request.args.get("next") or request.form.get("next") or ""
        if _is_safe_next_url(next_url):
            return redirect(next_url)
        if auth_user.is_admin:
            return redirect(url_for("admin.dashboard"))
        return redirect(url_for("main.index"))

    return render_template("login.html", email=email_val)


@auth_bp.route("/logout", methods=["POST", "GET"])
@login_required
def logout():
    logout_user()
    flash("You have been signed out safely.", "info")
    return redirect(url_for("main.index"))
