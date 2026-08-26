"""Browser tests for registration, sign-in and sign-out."""

from __future__ import annotations

import uuid

import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.regression]

PASSWORD = "Passw0rd123"


class TestRegistration:
    def test_a_new_user_can_register_through_the_browser(self, page):
        email = f"reg-{uuid.uuid4().hex[:10]}@example.test"
        page.register("Browser Newcomer", email, PASSWORD)
        assert "/profile" in page.url
        assert page.exists("profile-heading")
        assert page.exists("logout-button")

    def test_a_new_account_lands_on_a_working_dashboard(self, page):
        email = f"reg2-{uuid.uuid4().hex[:10]}@example.test"
        page.register("Second Newcomer", email, PASSWORD)
        page.open_dashboard()
        assert page.exists("carb-gauge")
        assert page.carb_percent() == 0.0

    @pytest.mark.negative
    def test_mismatched_passwords_are_reported_on_the_form(self, page):
        page.visit("/register")
        page.fill("register-name", "Mismatch")
        page.fill("register-email", f"mm-{uuid.uuid4().hex[:8]}@example.test")
        page.fill("register-password", PASSWORD)
        page.fill("register-confirm", "SomethingElse1")
        page.submit("register-submit")
        assert page.exists("register-error")
        assert "do not match" in page.text_of("register-error")

    @pytest.mark.negative
    def test_a_weak_password_is_reported_on_the_form(self, page):
        page.visit("/register")
        page.fill("register-name", "Weak Password")
        page.fill("register-email", f"weak-{uuid.uuid4().hex[:8]}@example.test")
        page.fill("register-password", "abc")
        page.fill("register-confirm", "abc")
        page.submit("register-submit")
        assert page.exists("error-password")
        assert "8 characters" in page.text_of("error-password")

    @pytest.mark.negative
    def test_a_duplicate_email_is_reported(self, page, e2e_user):
        page.visit("/register")
        page.fill("register-name", "Copy Cat")
        page.fill("register-email", e2e_user["email"])
        page.fill("register-password", PASSWORD)
        page.fill("register-confirm", PASSWORD)
        page.submit("register-submit")
        assert page.exists("register-error")
        assert "already exists" in page.text_of("register-error")


class TestSignIn:
    def test_a_registered_user_can_sign_in(self, page, e2e_user):
        page.sign_in(e2e_user["email"], e2e_user["password"])
        assert "/dashboard" in page.url
        assert page.exists("dashboard-heading")

    @pytest.mark.negative
    def test_a_wrong_password_is_rejected_with_a_generic_message(self, page, e2e_user):
        page.visit("/login")
        page.fill("login-email", e2e_user["email"])
        page.fill("login-password", "TotallyWrong1")
        page.submit("login-submit")
        assert page.exists("login-error")
        message = page.text_of("login-error")
        assert "incorrect" in message.lower()
        # The message must not reveal which half was wrong.
        assert "password is wrong" not in message.lower()
        assert "no such user" not in message.lower()

    @pytest.mark.negative
    def test_an_unknown_email_gets_the_same_message(self, page, e2e_user):
        page.visit("/login")
        page.fill("login-email", "nobody@example.test")
        page.fill("login-password", "TotallyWrong1")
        page.submit("login-submit")
        first = page.text_of("login-error")

        page.visit("/login")
        page.fill("login-email", e2e_user["email"])
        page.fill("login-password", "TotallyWrong1")
        page.submit("login-submit")
        assert page.text_of("login-error") == first


class TestProtectedRouting:
    def test_a_signed_out_visitor_is_sent_to_the_sign_in_page(self, page):
        page.visit("/dashboard")
        assert "/login" in page.url
        assert page.exists("login-heading")

    @pytest.mark.parametrize("path", ["/dashboard", "/foods", "/history", "/profile"])
    def test_every_private_page_redirects_when_signed_out(self, page, path):
        page.visit(path)
        assert "/login" in page.url

    def test_signing_out_returns_to_the_landing_page_and_locks_the_data(self, signed_in):
        signed_in.sign_out()
        assert signed_in.exists("landing-heading")
        signed_in.visit("/dashboard")
        assert "/login" in signed_in.url

    def test_the_navigation_reflects_the_session_state(self, page, e2e_user):
        page.visit("/")
        assert page.exists("nav-login")
        assert not page.exists("logout-button")
        page.sign_in(e2e_user["email"], e2e_user["password"])
        assert page.exists("logout-button")
        assert not page.exists("nav-login")


class TestNoConsoleErrors:
    @pytest.mark.parametrize("path", ["/", "/login", "/register", "/about"])
    def test_public_pages_load_without_javascript_errors(self, page, path):
        page.visit(path)
        assert page.console_errors() == []

    @pytest.mark.parametrize("path", ["/dashboard", "/foods", "/history", "/profile", "/foods/new"])
    def test_private_pages_load_without_javascript_errors(self, signed_in, path):
        signed_in.visit(path)
        assert signed_in.console_errors() == []
