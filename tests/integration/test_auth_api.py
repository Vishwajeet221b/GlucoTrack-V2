"""Integration tests for the authentication endpoints."""

from __future__ import annotations

import pytest

from tests.conftest import DEFAULT_PASSWORD, register, sign_in

pytestmark = pytest.mark.integration


class TestRegistration:
    def test_successful_registration_returns_the_new_user(self, client):
        response = register(client, "new@example.test")
        assert response.status_code == 201
        payload = response.get_json()["data"]
        assert payload["email"] == "new@example.test"
        assert payload["has_goals"] is True
        assert "password" not in payload
        assert "password_hash" not in payload

    def test_registration_signs_the_user_in(self, client):
        register(client, "auto@example.test")
        assert client.get("/api/v1/auth/me").status_code == 200

    def test_email_is_normalised(self, client):
        register(client, "  MiXeD@Example.TEST ")
        assert client.get("/api/v1/auth/me").get_json()["data"]["email"] == "mixed@example.test"

    @pytest.mark.negative
    def test_duplicate_email_is_a_conflict(self, client, app):
        register(client, "dup@example.test")
        other = app.test_client()
        response = register(other, "dup@example.test")
        assert response.status_code == 409
        assert response.get_json()["error"]["code"] == "email_already_registered"

    @pytest.mark.negative
    def test_duplicate_email_ignores_case(self, client, app):
        register(client, "case@example.test")
        response = register(app.test_client(), "CASE@EXAMPLE.TEST")
        assert response.status_code == 409

    @pytest.mark.negative
    @pytest.mark.parametrize(
        "payload,field",
        [
            ({"name": "", "email": "a@b.test", "password": DEFAULT_PASSWORD}, "name"),
            ({"name": "Ok", "email": "bad", "password": DEFAULT_PASSWORD}, "email"),
            ({"name": "Ok", "email": "a@b.test", "password": "short"}, "password"),
            ({}, "name"),
        ],
    )
    def test_invalid_payloads_report_the_field(self, client, payload, field):
        response = client.post("/api/v1/auth/register", json=payload)
        assert response.status_code == 400
        error = response.get_json()["error"]
        assert error["code"] == "validation_error"
        assert any(item["field"] == field for item in error["fields"])

    @pytest.mark.negative
    def test_non_object_body_is_rejected(self, client):
        response = client.post("/api/v1/auth/register", json=["not", "an", "object"])
        assert response.status_code == 400
        assert response.get_json()["error"]["code"] == "invalid_json"

    @pytest.mark.negative
    def test_malformed_json_is_rejected(self, client):
        response = client.post(
            "/api/v1/auth/register", data="{not json", content_type="application/json"
        )
        assert response.status_code == 400


class TestLogin:
    def test_successful_sign_in(self, client, user_factory):
        user_factory(email="login@example.test")
        response = sign_in(client, "login@example.test")
        assert response.status_code == 200
        assert response.get_json()["data"]["email"] == "login@example.test"

    def test_sign_in_is_case_insensitive_on_email(self, client, user_factory):
        user_factory(email="mixed@example.test")
        assert sign_in(client, "MIXED@Example.TEST").status_code == 200

    @pytest.mark.negative
    def test_wrong_password_is_rejected(self, client, user_factory):
        user_factory(email="wrong@example.test")
        response = sign_in(client, "wrong@example.test", "NotThePassword1")
        assert response.status_code == 401
        assert response.get_json()["error"]["code"] == "invalid_credentials"

    @pytest.mark.negative
    @pytest.mark.security
    def test_unknown_and_wrong_password_give_the_same_answer(self, client, user_factory):
        """No user enumeration: both paths must be indistinguishable."""
        user_factory(email="known@example.test")
        wrong_password = sign_in(client, "known@example.test", "NotThePassword1")
        unknown_user = sign_in(client, "nobody@example.test", "NotThePassword1")
        assert wrong_password.status_code == unknown_user.status_code == 401
        assert wrong_password.get_json() == unknown_user.get_json()

    @pytest.mark.negative
    def test_missing_password_is_a_validation_error_not_a_crash(self, client):
        response = client.post("/api/v1/auth/login", json={"email": "a@b.test"})
        assert response.status_code == 400

    @pytest.mark.negative
    def test_a_disabled_account_cannot_sign_in(self, client, app, user_factory):
        from app.extensions import db

        user = user_factory(email="disabled@example.test")
        user.is_disabled = True
        db.session.commit()
        response = sign_in(client, "disabled@example.test")
        assert response.status_code == 401
        assert response.get_json()["error"]["code"] == "account_disabled"


class TestSessionLifecycle:
    def test_me_requires_a_session(self, client):
        response = client.get("/api/v1/auth/me")
        assert response.status_code == 401
        assert response.get_json()["error"]["code"] == "authentication_required"

    def test_sign_out_ends_the_session(self, auth_client):
        assert auth_client.post("/api/v1/auth/logout").status_code == 200
        assert auth_client.get("/api/v1/auth/me").status_code == 401

    def test_sign_out_requires_a_session(self, client):
        assert client.post("/api/v1/auth/logout").status_code == 401

    def test_the_session_cookie_is_http_only_and_same_site(self, client, user_factory):
        user_factory(email="cookie@example.test")
        response = sign_in(client, "cookie@example.test")
        cookies = response.headers.getlist("Set-Cookie")
        session_cookie = next((value for value in cookies if value.startswith("glucotrack_session=")), None)
        assert session_cookie is not None
        assert "HttpOnly" in session_cookie
        assert "SameSite=Lax" in session_cookie

    def test_signing_in_as_a_second_user_replaces_the_session(self, app, user_factory):
        user_factory(email="first@example.test")
        user_factory(email="second@example.test")
        client = app.test_client()
        sign_in(client, "first@example.test")
        sign_in(client, "second@example.test")
        assert client.get("/api/v1/auth/me").get_json()["data"]["email"] == "second@example.test"


class TestHtmlAuthPages:
    """The HTML forms and the JSON API must agree; both are user-facing surfaces."""

    def test_registration_form_creates_an_account_and_redirects(self, client):
        response = client.post(
            "/register",
            data={
                "name": "Form User",
                "email": "form@example.test",
                "password": DEFAULT_PASSWORD,
                "confirm_password": DEFAULT_PASSWORD,
            },
        )
        assert response.status_code == 302
        assert "/profile" in response.headers["Location"]

    def test_registration_form_redisplays_errors(self, client):
        response = client.post("/register", data={"name": "", "email": "bad", "password": "x"})
        assert response.status_code == 400
        body = response.get_data(as_text=True)
        assert 'data-testid="error-email"' in body
        assert 'data-testid="error-password"' in body

    def test_login_form_signs_in_and_redirects_to_the_dashboard(self, client, user_factory):
        user_factory(email="formlogin@example.test")
        response = client.post(
            "/login", data={"email": "formlogin@example.test", "password": DEFAULT_PASSWORD}
        )
        assert response.status_code == 302
        assert "/dashboard" in response.headers["Location"]

    def test_login_form_shows_a_generic_error(self, client, user_factory):
        user_factory(email="formfail@example.test")
        response = client.post("/login", data={"email": "formfail@example.test", "password": "Nope1234"})
        assert response.status_code == 401
        assert "incorrect" in response.get_data(as_text=True).lower()

    @pytest.mark.security
    def test_the_next_parameter_cannot_redirect_off_site(self, client, user_factory):
        user_factory(email="nextparam@example.test")
        response = client.post(
            "/login?next=https://evil.example.com/steal",
            data={"email": "nextparam@example.test", "password": DEFAULT_PASSWORD},
        )
        assert response.status_code == 302
        assert "evil.example.com" not in response.headers["Location"]
        assert "/dashboard" in response.headers["Location"]

    @pytest.mark.security
    def test_a_same_site_next_parameter_is_honoured(self, client, user_factory):
        user_factory(email="nextok@example.test")
        response = client.post(
            "/login?next=/history",
            data={"email": "nextok@example.test", "password": DEFAULT_PASSWORD},
        )
        assert response.headers["Location"].endswith("/history")

    def test_signed_in_users_are_redirected_away_from_the_login_page(self, auth_client):
        response = auth_client.get("/login")
        assert response.status_code == 302
        assert "/dashboard" in response.headers["Location"]

    def test_signed_in_users_are_redirected_away_from_registration(self, auth_client):
        assert auth_client.get("/register").status_code == 302

    def test_change_password_updates_the_credential(self, auth_client):
        response = auth_client.post(
            "/account/password",
            data={
                "current_password": DEFAULT_PASSWORD,
                "new_password": "Brandnew123",
                "confirm_password": "Brandnew123",
            },
        )
        assert response.status_code == 302
        auth_client.post("/api/v1/auth/logout")
        assert sign_in(auth_client, "primary@example.test", "Brandnew123").status_code == 200
        assert sign_in(auth_client, "primary@example.test", DEFAULT_PASSWORD).status_code == 401

    @pytest.mark.negative
    def test_change_password_rejects_a_wrong_current_password(self, auth_client):
        response = auth_client.post(
            "/account/password",
            data={
                "current_password": "WrongOne1",
                "new_password": "Brandnew123",
                "confirm_password": "Brandnew123",
            },
        )
        assert response.status_code == 400
        assert sign_in(auth_client, "primary@example.test", DEFAULT_PASSWORD)


class TestMetaEndpoints:
    def test_health_is_public(self, client):
        payload = client.get("/api/v1/health").get_json()["data"]
        assert payload["status"] == "ok"
        assert payload["library_foods"] > 0
        assert "version" in payload

    def test_meta_publishes_the_enumerations_and_bounds(self, client):
        payload = client.get("/api/v1/meta").get_json()["data"]
        assert payload["meal_types"] == ["breakfast", "lunch", "dinner", "snack"]
        assert payload["quantity_units"] == ["g", "serving"]
        assert payload["bounds"]["quantity"]["max_grams"] == 5000.0
        assert payload["bounds"]["goals"]["carbs_g"]["max"] == 1000.0
