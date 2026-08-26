"""Configuration objects, one per run mode.

``create_app`` selects a class by name (``development``, ``testing``,
``security_testing``, ``production``), so tests can boot the same application
with different security postures - for example CSRF enforcement off for API
integration tests and on for the CSRF security tests.
"""

from __future__ import annotations

import os

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
DATA_DIR = os.path.join(BASE_DIR, "data")


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    """Settings shared by every mode."""

    APP_NAME = "GlucoTrack"
    APP_TAGLINE = "Carbohydrate-aware meal tracking and nutrition verification"

    SECRET_KEY = os.environ.get("GLUCOTRACK_SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "GLUCOTRACK_DATABASE_URI", "sqlite:///" + os.path.join(INSTANCE_DIR, "glucotrack.sqlite3")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    FOODS_CSV_PATH = os.environ.get("GLUCOTRACK_FOODS_CSV", os.path.join(DATA_DIR, "foods.csv"))

    # --- session and cookie hardening ------------------------------------- #
    SESSION_COOKIE_NAME = "glucotrack_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("GLUCOTRACK_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 12  # seconds
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_DURATION = 60 * 60 * 24 * 14

    # --- CSRF -------------------------------------------------------------- #
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = None  # tied to session lifetime instead
    WTF_CSRF_SSL_STRICT = False
    WTF_CSRF_HEADERS = ["X-CSRFToken", "X-CSRF-Token"]

    # --- login throttling -------------------------------------------------- #
    LOGIN_MAX_ATTEMPTS = 5
    LOGIN_LOCKOUT_SECONDS = 900  # 15 minutes
    LOGIN_THROTTLE_ENABLED = True

    # --- password hashing --------------------------------------------------- #
    # scrypt is Werkzeug's default; named explicitly so the cost is visible and
    # can be lowered in tests without changing application code.
    PASSWORD_HASH_METHOD = "scrypt:32768:8:1"

    # --- pagination and search --------------------------------------------- #
    FOOD_PAGE_SIZE = 20
    MAX_CUSTOM_FOODS_PER_USER = 200
    MAX_ENTRIES_PER_DAY = 60

    JSON_SORT_KEYS = False
    TEMPLATES_AUTO_RELOAD = False
    EXPLAIN_TEMPLATE_LOADING = False

    # Content-Security-Policy.
    #
    # 'script-src' is strict: every script is a file served from this origin,
    # there are no inline <script> blocks and no inline event handlers, so an
    # injected string can never execute. That is the directive that matters for
    # cross-site scripting.
    #
    # 'style-src' allows 'unsafe-inline' because progress meters and the
    # carbohydrate gauge express their value as an inline width / stroke length
    # on the element. Doing that server-side keeps those values readable without
    # JavaScript; the alternative (a nonce per response, or setting widths from
    # script) would make the core numbers JavaScript-dependent. Inline styles
    # cannot execute code, so this relaxation does not open an XSS path.
    CONTENT_SECURITY_POLICY = (
        "default-src 'self'; "
        "img-src 'self' data:; "
        "style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; "
        "font-src 'self'; "
        "connect-src 'self'; "
        "form-action 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "object-src 'none'"
    )


class DevelopmentConfig(Config):
    DEBUG = True
    TEMPLATES_AUTO_RELOAD = True


class TestingConfig(Config):
    TESTING = True
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.environ.get("GLUCOTRACK_TEST_DATABASE_URI", "sqlite:///:memory:")
    # CSRF is disabled here so functional and integration tests can post JSON
    # directly. The dedicated security suite uses SecurityTestingConfig, which
    # turns it back on, so the protection itself is still under test.
    WTF_CSRF_ENABLED = False
    LOGIN_THROTTLE_ENABLED = False
    # A cheap KDF keeps the suite fast; production uses the scrypt default.
    PASSWORD_HASH_METHOD = "pbkdf2:sha256:1000"
    SECRET_KEY = "testing-secret-key"


class SecurityTestingConfig(TestingConfig):
    """Testing, but with every protection switched on."""

    WTF_CSRF_ENABLED = True
    LOGIN_THROTTLE_ENABLED = True
    LOGIN_MAX_ATTEMPTS = 3
    LOGIN_LOCKOUT_SECONDS = 60


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = _bool("GLUCOTRACK_COOKIE_SECURE", True)
    PREFERRED_URL_SCHEME = "https"


CONFIGS = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "security_testing": SecurityTestingConfig,
    "production": ProductionConfig,
    "default": DevelopmentConfig,
}


def get_config(name: str | None = None):
    key = (name or os.environ.get("GLUCOTRACK_CONFIG") or "default").strip().lower()
    if key not in CONFIGS:
        raise ValueError(f"unknown configuration '{key}'; expected one of {', '.join(sorted(CONFIGS))}")
    return CONFIGS[key]
