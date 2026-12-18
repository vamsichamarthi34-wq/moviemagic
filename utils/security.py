"""Security decorators, thread-safe rate limiting, and audit helpers."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from functools import wraps
from typing import Callable, Deque, Dict, Tuple

from flask import abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter for sensitive routes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def is_allowed(self, key: str, max_requests: int, window_seconds: int) -> Tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            dq = self._hits[key]
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= max_requests:
                retry_after = max(1, int(dq[0] + window_seconds - now))
                return False, retry_after
            dq.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowRateLimiter()


def get_client_ip() -> str:
    """Extract client IP safely (supports reverse proxy X-Forwarded-For single hop)."""
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "127.0.0.1"


def rate_limit(config_key: str, default_limit: Tuple[int, int] = (10, 60)) -> Callable:
    """Decorator applying sliding-window rate limiting to POST/sensitive endpoints."""

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                max_req, window = current_app.config.get(config_key, default_limit)
                bucket = f"{config_key}:{request.endpoint}:{get_client_ip()}"
                allowed, retry_after = rate_limiter.is_allowed(bucket, max_req, window)
                if not allowed:
                    if request.is_json or request.path.startswith("/api/"):
                        return jsonify(
                            {
                                "error": "Too many requests. Please slow down and try again.",
                                "retry_after": retry_after,
                            }
                        ), 429
                    return (
                        render_template("errors/429.html", retry_after=retry_after),
                        429,
                    )
            return func(*args, **kwargs)

        return wrapper

    return decorator


def admin_required(func: Callable) -> Callable:
    """Restrict access exclusively to authenticated users with role == 'admin'."""

    @wraps(func)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            flash("Please sign in with an administrator account.", "warning")
            return redirect(url_for("auth.login", next=request.full_path))
        if getattr(current_user, "role", "user") != "admin":
            abort(403)
        return func(*args, **kwargs)

    return wrapper


def add_security_headers(response):
    """Attach standard HTTP security headers to every response."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
    )
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://fonts.googleapis.com; "
        "font-src 'self' https://cdnjs.cloudflare.com https://fonts.gstatic.com data:; "
        "img-src 'self' data: https:; "
        "frame-src https://www.youtube.com https://player.vimeo.com;",
    )
    return response
