"""Application configuration loaded cleanly from environment variables."""

import os
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _as_bool(value: str, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    """Base configuration class for Movie Magic."""

    APP_NAME = os.getenv("APP_NAME", "MOVIE MAGIC")
    APP_TAGLINE = os.getenv("APP_TAGLINE", "Your Movie. Your Moment. Your Magic.")
    CURRENCY_SYMBOL = os.getenv("CURRENCY_SYMBOL", "₹")

    SECRET_KEY = os.getenv("SECRET_KEY") or os.urandom(32).hex()
    FLASK_ENV = os.getenv("FLASK_ENV", "development")
    DEBUG = _as_bool(os.getenv("FLASK_DEBUG"), default=False)

    # Session & CSRF security
    SESSION_COOKIE_HTTPONLY = _as_bool(os.getenv("SESSION_COOKIE_HTTPONLY"), default=True)
    SESSION_COOKIE_SAMESITE = os.getenv("SESSION_COOKIE_SAMESITE", "Lax")
    SESSION_COOKIE_SECURE = _as_bool(os.getenv("SESSION_COOKIE_SECURE"), default=False)
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    WTF_CSRF_TIME_LIMIT = 3600

    # Database backend ("local" or "dynamodb")
    DB_BACKEND = os.getenv("DB_BACKEND", "local").strip().lower()
    LOCAL_DB_PATH = str(BASE_DIR / os.getenv("LOCAL_DB_PATH", "instance/local_db.json"))

    # AWS Settings (credentials come from EC2 IAM role / standard AWS SDK chain)
    AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
    DYNAMODB_TABLE_PREFIX = os.getenv("DYNAMODB_TABLE_PREFIX", "MovieMagic_")
    DYNAMODB_ENDPOINT_URL = os.getenv("DYNAMODB_ENDPOINT_URL") or None

    # SNS Settings
    SNS_ENABLED = _as_bool(os.getenv("SNS_ENABLED"), default=False)
    SNS_TOPIC_ARN = os.getenv("SNS_TOPIC_ARN", "").strip()
    SNS_LOCAL_OUTBOX_PATH = str(BASE_DIR / "instance/sns_outbox.log")

    # Booking & seat layout defaults
    MAX_SEATS_PER_BOOKING = int(os.getenv("MAX_SEATS_PER_BOOKING", "10"))
    DEFAULT_SEAT_PRICING = {
        "Silver": 180.00,
        "Gold": 280.00,
        "Platinum": 450.00,
    }

    # Rate limiting defaults (requests, window_seconds)
    RATE_LIMIT_LOGIN = (10, 60)
    RATE_LIMIT_REGISTER = (6, 60)
    RATE_LIMIT_BOOKING = (15, 60)


class TestingConfig(Config):
    """Isolated configuration for automated tests."""

    TESTING = True
    DEBUG = False
    DB_BACKEND = "local"
    SNS_ENABLED = False
    WTF_CSRF_ENABLED = True
    SESSION_COOKIE_SECURE = False
