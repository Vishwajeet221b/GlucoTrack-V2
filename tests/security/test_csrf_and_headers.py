"""CSRF protection, response headers, cookie flags and credential handling.

These run against ``security_app``, which is the testing configuration with every
protection switched back on, so the controls themselves are under test rather
than disabled for convenience.
"""

from __future__ import annotations

import re
from datetime import date

import pytest
from sqlalchemy import select

pytestmark = [pytest.mark.security, pytest.mark.regression]

CSRF_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')
TODAY = date.today().isoformat()
PASSWORD = "Passw0rd123"


def csrf_from(client, path="/login"):
    html = client.get(path).get_data(as_text=True)
    match = CSRF_RE.search(html)
    return match.group(1) if match else ""


@pytest.fixture
def secure_client(security_app):
    """A signed-in client on the hardened configuration."""
    from tests.conftest import create_user

    create_user(security_app, "secure@example.test")
    client = security_app.test_client()
    token = csrf_from(client, "/login")
    response = client.post(
        "/login", data={"email": "secure@example.test", "password": PASSWORD, "csrf_token": token}
    )
    assert response.status_code == 302, response.get_data(as_text=True)
    return client


@pytest.fixture
def secure_food_id(security_app):
    from app.extensions import db
    from app.models import Food

    with security_app.app_context():
        return db.session.scalar(
            select(Food.id).where(Food.name == "Chapati / roti (whole wheat)")
        )


class TestCsrfOnHtmlForms:
    def test_a_form_post_without_a_token_is_rejected(self, secure_client, secure_food_id):
        response = secure_client.post(
            "/entries",
            data={"food_id": secure_food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY},
        )
        assert response.status_code == 400
        assert "security token" in response.get_data(as_text=True)

    def test_a_form_post_with_a_valid_token_succeeds(self, secure_client, secure_food_id):
        token = csrf_from(secure_client, "/dashboard")
        response = secure_client.post(
            "/entries",
            data={"food_id": secure_food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY, "csrf_token": token},
        )
        assert response.status_code == 302

    def test_a_form_post_with_a_forged_token_is_rejected(self, secure_client, secure_food_id):
        response = secure_client.post(
            "/entries",
            data={"food_id": secure_food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY, "csrf_token": "forged-token-value"},
        )
        assert response.status_code == 400

    def test_registration_requires_a_token(self, security_app):
        client = security_app.test_client()
        response = client.post(
            "/register",
            data={"name": "No Token", "email": "notoken@example.test",
                  "password": PASSWORD, "confirm_password": PASSWORD},
        )
        assert response.status_code == 400

    def test_sign_out_requires_a_token(self, secure_client):
        assert secure_client.post("/logout").status_code == 400

    def test_deleting_an_entry_requires_a_token(self, secure_client, secure_food_id):
        token = csrf_from(secure_client, "/dashboard")
        secure_client.post(
            "/entries",
            data={"food_id": secure_food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY, "csrf_token": token},
        )
        entry_id = secure_client.get("/api/v1/entries").get_json()["data"]["entries"][0]["id"]
        assert secure_client.post(f"/entries/{entry_id}/delete").status_code == 400

    def test_saving_goals_requires_a_token(self, secure_client):
        response = secure_client.post(
            "/goals",
            data={"calories": 2000, "carbs_g": 200, "protein_g": 100, "fat_g": 70,
                  "sugar_g": 50, "fiber_g": 28, "sodium_mg": 2000},
        )
        assert response.status_code == 400


class TestCsrfOnTheApi:
    def test_a_state_changing_api_call_without_a_token_is_rejected(self, secure_client, secure_food_id):
        response = secure_client.post(
            "/api/v1/entries",
            json={"food_id": secure_food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY},
        )
        assert response.status_code == 400
        assert response.get_json()["error"]["code"] == "csrf_failed"

    def test_the_token_can_be_supplied_in_a_header(self, secure_client, secure_food_id):
        token = csrf_from(secure_client, "/dashboard")
        response = secure_client.post(
            "/api/v1/entries",
            json={"food_id": secure_food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY},
            headers={"X-CSRFToken": token},
        )
        assert response.status_code == 201

    @pytest.mark.parametrize("method", ["PUT", "DELETE"])
    def test_other_state_changing_methods_are_protected(self, secure_client, secure_food_id, method):
        token = csrf_from(secure_client, "/dashboard")
        created = secure_client.post(
            "/api/v1/entries",
            json={"food_id": secure_food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY},
            headers={"X-CSRFToken": token},
        ).get_json()["data"]["entry"]
        response = secure_client.open(
            f"/api/v1/entries/{created['id']}",
            method=method,
            json={"meal_type": "lunch", "quantity": 2, "unit": "serving"},
        )
        assert response.status_code == 400

    def test_read_only_requests_do_not_need_a_token(self, secure_client):
        for path in ("/api/v1/dashboard", "/api/v1/history", "/api/v1/foods", "/api/v1/goals"):
            assert secure_client.get(path).status_code == 200

    def test_the_page_publishes_the_token_for_the_javascript_layer(self, secure_client):
        body = secure_client.get("/dashboard").get_data(as_text=True)
        assert 'name="csrf-token"' in body


class TestSecurityHeaders:
    EXPECTED = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Cross-Origin-Opener-Policy": "same-origin",
    }

    @pytest.mark.parametrize("header,value", sorted(EXPECTED.items()))
    def test_header_is_present_on_a_page(self, auth_client, header, value):
        assert auth_client.get("/dashboard").headers.get(header) == value

    @pytest.mark.parametrize("header,value", sorted(EXPECTED.items()))
    def test_header_is_present_on_an_api_response(self, auth_client, header, value):
        assert auth_client.get("/api/v1/health").headers.get(header) == value

    @pytest.mark.parametrize("header,value", sorted(EXPECTED.items()))
    def test_header_is_present_on_an_error_response(self, client, header, value):
        assert client.get("/no/such/page").headers.get(header) == value

    def test_a_permissions_policy_is_sent(self, auth_client):
        policy = auth_client.get("/dashboard").headers.get("Permissions-Policy", "")
        assert "geolocation=()" in policy
        assert "camera=()" in policy

    def test_a_content_security_policy_is_sent(self, auth_client):
        policy = auth_client.get("/dashboard").headers.get("Content-Security-Policy", "")
        assert "default-src 'self'" in policy

    def test_api_responses_are_not_cached(self, auth_client):
        assert auth_client.get("/api/v1/dashboard").headers.get("Cache-Control") == "no-store"

    def test_hsts_is_only_sent_when_cookies_are_secure(self, app, auth_client):
        # The header is decided at request time from the current configuration,
        # so flipping the flag is enough - no re-registration needed.
        assert "Strict-Transport-Security" not in auth_client.get("/dashboard").headers
        app.config["SESSION_COOKIE_SECURE"] = True
        assert "Strict-Transport-Security" in app.test_client().get("/login").headers


class TestCookieFlags:
    def test_the_session_cookie_is_not_readable_by_script(self, client, app):
        from tests.conftest import create_user, sign_in

        create_user(app, "flags@example.test")
        response = sign_in(client, "flags@example.test")
        cookie = next(
            value for value in response.headers.getlist("Set-Cookie")
            if value.startswith("glucotrack_session=")
        )
        assert "HttpOnly" in cookie

    def test_the_session_cookie_is_same_site_lax(self, client, app):
        from tests.conftest import create_user, sign_in

        create_user(app, "samesite@example.test")
        response = sign_in(client, "samesite@example.test")
        cookie = next(
            value for value in response.headers.getlist("Set-Cookie")
            if value.startswith("glucotrack_session=")
        )
        assert "SameSite=Lax" in cookie

    def test_production_configuration_marks_cookies_secure(self):
        from app.config import ProductionConfig

        assert ProductionConfig.SESSION_COOKIE_SECURE is True
        assert ProductionConfig.SESSION_COOKIE_HTTPONLY is True
        assert ProductionConfig.SESSION_COOKIE_SAMESITE == "Lax"


class TestPasswordHandling:
    def test_the_stored_credential_is_a_hash_not_the_password(self, app):
        from app.extensions import db
        from app.models import User
        from tests.conftest import create_user

        create_user(app, "hashcheck@example.test")
        with app.app_context():
            user = db.session.scalar(select(User).where(User.email == "hashcheck@example.test"))
            assert PASSWORD not in user.password_hash
            assert user.password_hash.startswith(("pbkdf2:", "scrypt:"))
            assert len(user.password_hash) > 40

    def test_production_uses_a_strong_key_derivation_function(self):
        from app.config import Config

        assert Config.PASSWORD_HASH_METHOD.startswith("scrypt")

    def test_the_password_is_never_returned_by_any_endpoint(self, auth_client):
        for path in ("/api/v1/auth/me", "/api/v1/profile", "/api/v1/goals", "/api/v1/dashboard"):
            body = auth_client.get(path).get_data(as_text=True)
            assert "password" not in body.lower()

    def test_the_password_is_never_rendered_into_a_page(self, auth_client):
        for path in ("/dashboard", "/profile", "/foods"):
            body = auth_client.get(path).get_data(as_text=True)
            assert PASSWORD not in body

    def test_a_login_failure_does_not_reveal_whether_the_account_exists(self, client, app):
        from tests.conftest import create_user

        create_user(app, "exists@example.test")
        known = client.post(
            "/api/v1/auth/login", json={"email": "exists@example.test", "password": "Wrong1234"}
        )
        unknown = client.post(
            "/api/v1/auth/login", json={"email": "missing@example.test", "password": "Wrong1234"}
        )
        assert known.status_code == unknown.status_code
        assert known.get_json() == unknown.get_json()


class TestLoginThrottling:
    """These run on the hardened configuration, so every POST carries a token.

    Sending the token is not incidental: it proves the throttle is reached
    *after* CSRF validation, which is the order the controls must run in.
    """

    @staticmethod
    def _attempt(client, email, password):
        return client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
            headers={"X-CSRFToken": csrf_from(client, "/login")},
        )

    def test_repeated_failures_are_eventually_blocked(self, security_app):
        from tests.conftest import create_user

        create_user(security_app, "throttled@example.test")
        client = security_app.test_client()
        max_attempts = security_app.config["LOGIN_MAX_ATTEMPTS"]

        for _ in range(max_attempts):
            assert self._attempt(client, "throttled@example.test", "Wrong1234").status_code == 401

        blocked = self._attempt(client, "throttled@example.test", "Wrong1234")
        assert blocked.status_code == 429
        assert blocked.get_json()["error"]["code"] == "too_many_login_attempts"

    def test_the_correct_password_is_also_blocked_while_locked_out(self, security_app):
        from tests.conftest import create_user

        create_user(security_app, "locked@example.test")
        client = security_app.test_client()
        for _ in range(security_app.config["LOGIN_MAX_ATTEMPTS"]):
            self._attempt(client, "locked@example.test", "Wrong1234")
        assert self._attempt(client, "locked@example.test", PASSWORD).status_code == 429

    def test_the_throttle_is_scoped_to_one_account(self, security_app):
        from tests.conftest import create_user

        create_user(security_app, "victim@example.test")
        create_user(security_app, "bystander@example.test")
        client = security_app.test_client()
        for _ in range(security_app.config["LOGIN_MAX_ATTEMPTS"] + 1):
            self._attempt(client, "victim@example.test", "Wrong1234")
        # A different account is unaffected.
        assert self._attempt(client, "bystander@example.test", PASSWORD).status_code == 200

    def test_a_successful_sign_in_clears_the_counter(self, security_app):
        from tests.conftest import create_user

        create_user(security_app, "cleared@example.test")
        client = security_app.test_client()
        max_attempts = security_app.config["LOGIN_MAX_ATTEMPTS"]
        for _ in range(max_attempts - 1):
            self._attempt(client, "cleared@example.test", "Wrong1234")
        assert self._attempt(client, "cleared@example.test", PASSWORD).status_code == 200

        # The counter was reset, so a fresh client gets the full allowance again.
        fresh = security_app.test_client()
        for _ in range(max_attempts - 1):
            assert self._attempt(fresh, "cleared@example.test", "Wrong1234").status_code == 401

    def test_the_lockout_message_tells_the_user_how_long_to_wait(self, security_app):
        from tests.conftest import create_user

        create_user(security_app, "waitmsg@example.test")
        client = security_app.test_client()
        for _ in range(security_app.config["LOGIN_MAX_ATTEMPTS"] + 1):
            response = self._attempt(client, "waitmsg@example.test", "Wrong1234")
        assert response.status_code == 429
        assert "minute" in response.get_json()["error"]["message"]

    def test_the_html_login_form_is_throttled_too(self, security_app):
        from tests.conftest import create_user

        create_user(security_app, "htmlthrottle@example.test")
        client = security_app.test_client()
        for _ in range(security_app.config["LOGIN_MAX_ATTEMPTS"]):
            token = csrf_from(client, "/login")
            client.post(
                "/login",
                data={"email": "htmlthrottle@example.test", "password": "Wrong1234", "csrf_token": token},
            )
        token = csrf_from(client, "/login")
        response = client.post(
            "/login",
            data={"email": "htmlthrottle@example.test", "password": "Wrong1234", "csrf_token": token},
        )
        assert response.status_code == 429
        assert b"Too many failed sign-in attempts" in response.data

    def test_throttling_is_off_in_the_plain_testing_configuration(self, app):
        """Otherwise every other test in the suite would eventually be locked out."""
        assert app.config["LOGIN_THROTTLE_ENABLED"] is False
