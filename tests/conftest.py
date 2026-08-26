"""Shared fixtures.

Two application fixtures, chosen by what a test needs:

``app``       function-scoped, in-memory SQLite, seeded with the 36-food test
              subset in ``tests/fixtures/foods_test.csv``.  Fast and completely
              isolated - the default for unit-adjacent, integration, functional
              and security tests.
``full_app``  session-scoped, temp-file SQLite, seeded with the whole shipped
              food library.  Used by performance tests, dataset tests and the
              live server behind the browser tests.

Client fixtures layer on top: ``client`` (anonymous), ``auth_client`` (a
registered user with goals), ``second_client`` (a different user, for
authorisation tests).
"""

from __future__ import annotations

import os
import re
import sys
import threading
import time
from datetime import date, timedelta
from typing import Dict, Optional
from wsgiref.simple_server import WSGIRequestHandler, make_server

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.services import seed_service  # noqa: E402

FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
TEST_FOODS_CSV = os.path.join(FIXTURES_DIR, "foods_test.csv")
FULL_FOODS_CSV = os.path.join(ROOT, "data", "foods.csv")

CSRF_INPUT_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')

DEFAULT_PASSWORD = "Passw0rd123"

STANDARD_GOALS = {
    "calories": 2000,
    "carbs_g": 200,
    "protein_g": 100,
    "fat_g": 70,
    "sugar_g": 50,
    "fiber_g": 28,
    "sodium_mg": 2000,
}

STANDARD_PROFILE = {
    "age": 30,
    "sex": "female",
    "height_cm": 165.0,
    "weight_kg": 62.0,
    "activity_level": "moderate",
    "goal_type": "maintain",
    "dietary_preference": "vegetarian",
}


# --------------------------------------------------------------------------- #
# Applications
# --------------------------------------------------------------------------- #
def _build_app(config_name: str):
    """Create an application with a seeded in-memory database.

    Note what this fixture deliberately does *not* do: it does not leave an
    application context pushed while the test runs.  Flask only pushes a new
    application context per request when none is already active, so an ambient
    context would make every test-client request share one ``flask.g`` - and
    Flask-Login caches the signed-in user on ``g``.  Two test clients would then
    appear to be the same user, silently invalidating every authorisation test.
    Tests that need direct ORM access ask for the ``app_ctx`` fixture instead.
    """
    application = create_app(
        config_name,
        FOODS_CSV_PATH=TEST_FOODS_CSV,
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
    )
    with application.app_context():
        db.create_all()
        seed_service.seed_foods(TEST_FOODS_CSV)
    return application


def _teardown_app(application) -> None:
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def app():
    """Isolated application with an in-memory database and the test food set."""
    application = _build_app("testing")
    yield application
    _teardown_app(application)


@pytest.fixture
def security_app():
    """Same, but with CSRF and login throttling switched on."""
    application = _build_app("security_testing")
    yield application
    _teardown_app(application)


@pytest.fixture
def app_ctx(app):
    """An application context, for tests that use the ORM directly."""
    with app.app_context():
        yield app


@pytest.fixture
def security_app_ctx(security_app):
    with security_app.app_context():
        yield security_app


@pytest.fixture(scope="session")
def full_app(tmp_path_factory):
    """Session-scoped application seeded with the entire shipped food library."""
    database = tmp_path_factory.mktemp("glucotrack") / "full.sqlite3"
    application = create_app(
        "testing",
        FOODS_CSV_PATH=FULL_FOODS_CSV,
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{database}",
        LOGIN_THROTTLE_ENABLED=False,
    )
    with application.app_context():
        db.create_all()
        seed_service.seed_foods(FULL_FOODS_CSV)
    return application


# --------------------------------------------------------------------------- #
# Clients
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(app):
    return app.test_client()


def csrf_token(test_client, path: str = "/login") -> str:
    html = test_client.get(path).get_data(as_text=True)
    match = CSRF_INPUT_RE.search(html)
    return match.group(1) if match else ""


def register(test_client, email: str, password: str = DEFAULT_PASSWORD, name: str = "Test User"):
    return test_client.post(
        "/api/v1/auth/register",
        json={"name": name, "email": email, "password": password},
    )


def sign_in(test_client, email: str, password: str = DEFAULT_PASSWORD):
    return test_client.post("/api/v1/auth/login", json={"email": email, "password": password})


def create_user(
    application,
    email: str,
    with_profile: bool = True,
    with_goals: bool = True,
    name: str = "Test User",
    profile: Optional[Dict] = None,
    goals: Optional[Dict] = None,
):
    """Create a user in its own application context; returns ``(id, email)``."""
    from app.services import user_service

    with application.app_context():
        user = user_service.register_user(
            {"name": name, "email": email, "password": DEFAULT_PASSWORD}
        )
        if with_profile:
            user_service.save_profile(user, dict(STANDARD_PROFILE, **(profile or {})))
        if with_goals:
            user_service.save_goals(user, dict(STANDARD_GOALS, **(goals or {})))
        return user.id, user.email


@pytest.fixture
def user_factory(app_ctx):
    """Create users and return the live ORM objects.

    Requires an application context, so it depends on ``app_ctx``.  Client-based
    tests should use ``auth_client`` / ``second_client`` instead.
    """
    counter = {"n": 0}

    def make(email: Optional[str] = None, with_profile: bool = True, with_goals: bool = True, **overrides):
        from app.services import user_service

        counter["n"] += 1
        address = email or f"user{counter['n']}@example.test"
        user = user_service.register_user(
            {"name": overrides.get("name", f"User {counter['n']}"), "email": address, "password": DEFAULT_PASSWORD}
        )
        if with_profile:
            user_service.save_profile(user, dict(STANDARD_PROFILE, **overrides.get("profile", {})))
        if with_goals:
            user_service.save_goals(user, dict(STANDARD_GOALS, **overrides.get("goals", {})))
        return user

    return make


def _signed_in_client(application, email: str, **kwargs):
    user_id, address = create_user(application, email, **kwargs)
    test_client = application.test_client()
    response = sign_in(test_client, address)
    assert response.status_code == 200, response.get_data(as_text=True)
    test_client.user_id = user_id  # type: ignore[attr-defined]
    test_client.user_email = address  # type: ignore[attr-defined]
    return test_client


@pytest.fixture
def auth_client(app):
    """A signed-in client for a user with the standard profile and goals."""
    return _signed_in_client(app, "primary@example.test", name="Primary User")


@pytest.fixture
def second_client(app):
    """A second signed-in client, for cross-user authorisation checks."""
    return _signed_in_client(app, "intruder@example.test", name="Intruder User")


# --------------------------------------------------------------------------- #
# Data helpers
# --------------------------------------------------------------------------- #
@pytest.fixture
def foods(app) -> Dict[str, int]:
    """``{food name: id}`` for every seeded test food - plain data, no ORM objects."""
    from sqlalchemy import select

    from app.models import Food

    with app.app_context():
        return {food.name: food.id for food in db.session.execute(select(Food)).scalars()}


@pytest.fixture
def food_id(foods):
    """The id of a well-known, stable test food (chapati)."""
    return foods["Chapati / roti (whole wheat)"]


@pytest.fixture
def today() -> date:
    return date.today()


@pytest.fixture
def yesterday() -> date:
    return date.today() - timedelta(days=1)


def log_entry(test_client, food_id: int, meal: str = "lunch", quantity: float = 1,
              unit: str = "serving", day: Optional[date] = None, note: Optional[str] = None):
    payload = {
        "food_id": food_id,
        "meal_type": meal,
        "quantity": quantity,
        "unit": unit,
        "log_date": (day or date.today()).isoformat(),
    }
    if note:
        payload["note"] = note
    return test_client.post("/api/v1/entries", json=payload)


@pytest.fixture
def logger(auth_client):
    """Convenience: log an entry and return the created entry dictionary."""

    def make(food_id: int, meal: str = "lunch", quantity: float = 1, unit: str = "serving",
             day: Optional[date] = None, note: Optional[str] = None):
        response = log_entry(auth_client, food_id, meal, quantity, unit, day, note)
        assert response.status_code == 201, response.get_data(as_text=True)
        return response.get_json()["data"]["entry"]

    return make


# --------------------------------------------------------------------------- #
# Live server (browser tests)
# --------------------------------------------------------------------------- #
class _QuietHandler(WSGIRequestHandler):
    def log_message(self, *args, **kwargs):  # pragma: no cover - silence the log
        pass


class LiveServer:
    def __init__(self, application, host: str = "127.0.0.1", port: int = 0) -> None:
        self.app = application
        self._server = make_server(host, port, application, handler_class=_QuietHandler)
        self.port = self._server.server_port
        self.host = host
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> "LiveServer":
        self._thread.start()
        deadline = time.time() + 10
        import urllib.error
        import urllib.request

        while time.time() < deadline:
            try:
                with urllib.request.urlopen(self.url + "/api/v1/health", timeout=1) as response:
                    if response.status == 200:
                        return self
            except (urllib.error.URLError, OSError):
                time.sleep(0.05)
        raise RuntimeError("live server did not become ready")

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
