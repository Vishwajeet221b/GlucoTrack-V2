"""GlucoTrack application factory.

    from app import create_app
    app = create_app("development")

Layering, outermost first:

    blueprints (HTTP)  ->  services (orchestration)  ->  core (pure maths)
                                   |
                               models (SQLAlchemy)

``app.core`` never imports anything above it, which is why the nutrition
calculations can be unit-tested with no application context at all.
"""

from __future__ import annotations

import os
from datetime import date, datetime
from typing import Optional

from flask import Flask, jsonify, redirect, request, url_for
from flask_wtf.csrf import CSRFError, generate_csrf

from .config import INSTANCE_DIR, get_config
from .errors import Unauthorized, register_error_handlers
from .extensions import csrf, db, login_manager
from .security import build_throttle, register_security_headers

__version__ = "1.0.0"


def create_app(config_name: Optional[str] = None, **overrides) -> Flask:
    app = Flask(__name__, instance_relative_config=False)
    app.config.from_object(get_config(config_name))
    if overrides:
        app.config.update(overrides)

    _ensure_instance_dir(app)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    _configure_login(app)
    register_security_headers(app)
    register_error_handlers(app)
    _register_csrf_handler(app)
    _register_blueprints(app)
    _register_template_helpers(app)
    _register_cli(app)

    app.extensions["login_throttle"] = build_throttle(app)

    with app.app_context():
        # SQLite needs foreign keys switched on per connection for ON DELETE
        # CASCADE to actually cascade.
        _enable_sqlite_foreign_keys()

    return app


def _ensure_instance_dir(app: Flask) -> None:
    uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
    if uri.startswith("sqlite:///") and ":memory:" not in uri:
        os.makedirs(INSTANCE_DIR, exist_ok=True)


def _enable_sqlite_foreign_keys() -> None:
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    if getattr(_enable_sqlite_foreign_keys, "_registered", False):
        return

    @event.listens_for(Engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):  # pragma: no cover
        module = type(dbapi_connection).__module__ or ""
        if "sqlite" not in module:
            return
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    _enable_sqlite_foreign_keys._registered = True  # type: ignore[attr-defined]


def _configure_login(app: Flask) -> None:
    from .models import User

    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please sign in to continue."
    login_manager.login_message_category = "info"
    login_manager.session_protection = "strong"

    @login_manager.user_loader
    def _load_user(user_id: str):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    @login_manager.unauthorized_handler
    def _unauthorized():
        if request.path.startswith("/api/"):
            error = Unauthorized("You must be signed in to do that.", code="authentication_required")
            return jsonify({"error": error.to_payload()}), error.status_code
        return redirect(url_for("auth.login", next=request.full_path if request.query_string else request.path))


def _register_csrf_handler(app: Flask) -> None:
    @app.errorhandler(CSRFError)
    def _handle_csrf(error: CSRFError):
        message = "Your session expired or the request was missing its security token. Please try again."
        if request.path.startswith("/api/"):
            return jsonify({"error": {"code": "csrf_failed", "message": message}}), 400
        from flask import render_template

        return render_template("errors/400.html", message=message), 400


def _register_blueprints(app: Flask) -> None:
    from .blueprints.api import api_bp
    from .blueprints.auth import auth_bp
    from .blueprints.pages import pages_bp

    app.register_blueprint(pages_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(api_bp)


def _register_template_helpers(app: Flask) -> None:
    from .core.constants import (
        ACTIVITY_LABELS,
        DIETARY_PREFERENCE_LABELS,
        FOOD_CATEGORIES,
        GOAL_TYPE_LABELS,
        MEAL_LABELS,
        MEAL_TYPES,
        NUTRIENT_LABELS,
        NUTRIENT_UNITS,
    )

    @app.context_processor
    def _inject_globals():
        return {
            "app_name": app.config["APP_NAME"],
            "app_tagline": app.config["APP_TAGLINE"],
            "app_version": __version__,
            "csrf_token_value": generate_csrf,
            "today_iso": date.today().isoformat(),
            "current_year": datetime.now().year,
            "MEAL_TYPES": MEAL_TYPES,
            "MEAL_LABELS": MEAL_LABELS,
            "NUTRIENT_LABELS": NUTRIENT_LABELS,
            "NUTRIENT_UNITS": NUTRIENT_UNITS,
            "FOOD_CATEGORIES": FOOD_CATEGORIES,
            "ACTIVITY_LABELS": ACTIVITY_LABELS,
            "GOAL_TYPE_LABELS": GOAL_TYPE_LABELS,
            "DIETARY_PREFERENCE_LABELS": DIETARY_PREFERENCE_LABELS,
        }

    @app.template_filter("num")
    def _num(value, digits: int = 1):
        """Render a number without a trailing '.0' when it is a whole number."""
        if value is None:
            return "-"
        try:
            number = float(value)
        except (TypeError, ValueError):
            return value
        if abs(number - round(number)) < 1e-9:
            return f"{int(round(number)):,}"
        return f"{number:,.{digits}f}"


def _register_cli(app: Flask) -> None:
    import click

    from .services import seed_service

    @app.cli.command("init-db")
    @click.option("--drop", is_flag=True, help="Drop every table first.")
    def init_db(drop: bool) -> None:
        """Create the database schema."""
        if drop:
            db.drop_all()
            click.echo("dropped all tables")
        db.create_all()
        click.echo("schema created")

    @app.cli.command("seed-foods")
    @click.option("--limit", type=int, default=None, help="Only load the first N foods.")
    def seed_foods_command(limit: Optional[int]) -> None:
        """Load the shared food library from data/foods.csv."""
        db.create_all()
        result = seed_service.seed_foods(app.config["FOODS_CSV_PATH"], limit=limit)
        click.echo(f"food library: {result.summary()}")
        for problem in (result.problems or [])[:10]:
            click.echo(f"  ! {problem}")

    @app.cli.command("create-demo-user")
    @click.option("--email", default="demo@glucotrack.test")
    @click.option("--password", default="Demo1234")
    def create_demo_user(email: str, password: str) -> None:
        """Create a demo account with a profile, goals and a week of entries."""
        from .demo import create_demo_data

        summary = create_demo_data(email=email, password=password)
        click.echo(summary)
