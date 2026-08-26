"""Fixtures for the Selenium browser tests.

One live server and one browser are started for the whole session; each test gets
a fresh user account, so tests stay independent without paying to restart Chrome
between them.

If no usable Chrome/chromedriver pair is present, every test here is skipped with
an explanatory message rather than failing - the rest of the suite still runs.
"""

from __future__ import annotations

import os
import uuid

import pytest

from tests.conftest import DEFAULT_PASSWORD, FULL_FOODS_CSV, LiveServer, STANDARD_GOALS, STANDARD_PROFILE
from tests.e2e.driver import DriverUnavailable, build_driver, describe_environment

SCREENSHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")


@pytest.fixture(scope="session")
def e2e_app(tmp_path_factory):
    from app import create_app
    from app.extensions import db
    from app.services import seed_service

    database = tmp_path_factory.mktemp("glucotrack-e2e") / "e2e.sqlite3"
    application = create_app(
        "testing",
        FOODS_CSV_PATH=FULL_FOODS_CSV,
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{database}",
        LOGIN_THROTTLE_ENABLED=False,
        WTF_CSRF_ENABLED=True,  # the browser sends real tokens, so keep them on
        SECRET_KEY="e2e-secret-key",
    )
    with application.app_context():
        db.create_all()
        seed_service.seed_foods(FULL_FOODS_CSV)
    return application


@pytest.fixture(scope="session")
def live_server(e2e_app):
    server = LiveServer(e2e_app).start()
    yield server
    server.stop()


@pytest.fixture(scope="session")
def driver():
    try:
        instance = build_driver()
    except DriverUnavailable as error:
        pytest.skip(f"browser tests skipped - {error}\n{describe_environment()}")
    yield instance
    instance.quit()


@pytest.fixture
def fresh_driver(driver, live_server):
    """A driver with no cookies, pointed at the live server."""
    driver.delete_all_cookies()
    driver.get(live_server.url + "/")
    driver.delete_all_cookies()
    return driver


@pytest.fixture
def e2e_user(e2e_app):
    """A unique account with the standard profile and goals, created directly."""
    from app.services import user_service

    email = f"e2e-{uuid.uuid4().hex[:12]}@example.test"
    with e2e_app.app_context():
        user = user_service.register_user(
            {"name": "Browser Tester", "email": email, "password": DEFAULT_PASSWORD}
        )
        user_service.save_profile(user, STANDARD_PROFILE)
        user_service.save_goals(user, STANDARD_GOALS)
        return {"id": user.id, "email": email, "password": DEFAULT_PASSWORD}


@pytest.fixture
def page(fresh_driver, live_server):
    from tests.e2e.pages import GlucoTrackPage

    instance = GlucoTrackPage(fresh_driver, live_server.url)
    # The browser log is shared across the session; empty it so each test only
    # ever sees messages it caused.
    instance.drain_console()
    return instance


@pytest.fixture
def signed_in(page, e2e_user):
    page.sign_in(e2e_user["email"], e2e_user["password"])
    return page


@pytest.fixture(autouse=True)
def _capture_screenshot_on_failure(request):
    """Save a screenshot when a browser test fails - the first thing you want."""
    yield
    report = getattr(request.node, "rep_call", None)
    if report is None or not report.failed:
        return
    driver = request.node.funcargs.get("fresh_driver") or request.node.funcargs.get("driver")
    if driver is None:
        return
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)
    path = os.path.join(SCREENSHOT_DIR, f"{request.node.name}.png")
    try:
        driver.save_screenshot(path)
        print(f"\nscreenshot written to {path}")
    except Exception:  # pragma: no cover - best effort
        pass


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    setattr(item, f"rep_{call.when}", outcome.get_result())
