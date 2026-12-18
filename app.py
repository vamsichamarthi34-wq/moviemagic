"""MOVIE MAGIC - Smart Movie Ticket Booking System (Flask Application Entry Point)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional, Type

from flask import Flask, render_template
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect

from config import Config
from models.schemas import AuthUser
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.bookings import bookings_bp
from routes.main import main_bp
from routes.movies import movies_bp
from services.dynamodb_service import create_database_adapter
from services.sns_service import SNSService
from utils.security import add_security_headers

csrf = CSRFProtect()
login_manager = LoginManager()


def create_app(config_class: Optional[Type[Config]] = None) -> Flask:
    """Create and configure the Movie Magic Flask application."""
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class or Config)

    # Configure structured logging for CloudWatch / systemd journal
    logging.basicConfig(
        level=logging.INFO if not app.debug else logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # Initialize extensions
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please sign in to access your Movie Magic tickets."
    login_manager.login_message_category = "warning"

    # Initialize Database & SNS services
    db = create_database_adapter(app.config)
    sns = SNSService(
        enabled=app.config["SNS_ENABLED"],
        topic_arn=app.config["SNS_TOPIC_ARN"],
        region_name=app.config["AWS_REGION"],
        currency_symbol=app.config["CURRENCY_SYMBOL"],
        local_outbox_path=app.config["SNS_LOCAL_OUTBOX_PATH"],
    )
    app.extensions["db"] = db
    app.extensions["sns"] = sns

    @login_manager.user_loader
    def load_user(user_id: str) -> Optional[AuthUser]:
        record = db.get_user_by_id(user_id)
        return AuthUser(record) if record else None

    # Register blueprints
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(movies_bp)
    app.register_blueprint(bookings_bp)
    app.register_blueprint(admin_bp)

    # Global template helpers
    @app.context_processor
    def inject_globals():
        try:
            nav_cities = sorted({c["city"] for c in db.list_cinemas() if c.get("city")})
        except Exception:
            nav_cities = []
        return {
            "app_name": app.config["APP_NAME"],
            "app_tagline": app.config["APP_TAGLINE"],
            "currency": app.config["CURRENCY_SYMBOL"],
            "db_backend": db.backend_name,
            "sns_enabled": app.config["SNS_ENABLED"],
            "current_year": datetime.now(timezone.utc).year,
            "nav_cities": nav_cities,
        }

    # Security headers on all responses
    app.after_request(add_security_headers)

    # Safe error pages (never leak stack traces)
    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("errors/404.html"), 404

    @app.errorhandler(429)
    def too_many_requests(_err):
        return render_template("errors/429.html", retry_after=60), 429

    @app.errorhandler(500)
    def server_error(_err):
        app.logger.exception("Unhandled internal server error")
        return render_template("errors/500.html"), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=app.config.get("DEBUG", False))
