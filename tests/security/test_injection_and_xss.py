"""Injection and output-encoding tests.

SQL injection is resisted structurally: every query goes through SQLAlchemy with
bound parameters, and search terms additionally have LIKE metacharacters escaped.
Cross-site scripting is resisted by Jinja's autoescaping plus a script-src CSP
that forbids inline execution.  These tests prove both, rather than assuming them.
"""

from __future__ import annotations

from datetime import date
from urllib.parse import quote

import pytest
from sqlalchemy import func, select

pytestmark = [pytest.mark.security, pytest.mark.negative]


def assert_escaped(body: str, payload: str) -> None:
    """The payload must appear only in escaped form, never as live markup.

    Checking for a substring such as "onerror=alert" is not good enough: that
    substring is harmless once the surrounding angle brackets are entity-encoded.
    The real property is that the raw payload never reaches the document intact,
    while its escaped equivalent does - so the text is still shown to the user.
    """
    from markupsafe import escape

    dangerous = any(character in payload for character in "<>\"'")
    if dangerous:
        assert payload not in body, f"unescaped payload reached the page: {payload}"
    assert str(escape(payload)) in body, f"escaped payload is missing from the page: {payload}"

TODAY = date.today().isoformat()

SQL_PAYLOADS = [
    "' OR '1'='1",
    "'; DROP TABLE foods; --",
    "' UNION SELECT password_hash FROM users --",
    "1' OR 1=1 --",
    "admin'--",
    '" OR ""="',
    "'; DELETE FROM meal_entries; --",
    "%' OR name LIKE '%",
    "\\' OR 1=1 --",
    "') OR ('1'='1",
    "1; SELECT * FROM users",
    "' AND SLEEP(5) --",
]

XSS_PAYLOADS = [
    "<script>alert('xss')</script>",
    "<img src=x onerror=alert(1)>",
    '"><script>alert(1)</script>',
    "<svg/onload=alert(1)>",
    "javascript:alert(1)",
    "<iframe src=javascript:alert(1)>",
    "'><img src=x onerror=alert(document.cookie)>",
    "<body onload=alert(1)>",
    "</textarea><script>alert(1)</script>",
]


class TestSqlInjectionInSearch:
    @pytest.mark.parametrize("payload", SQL_PAYLOADS)
    def test_search_survives_the_payload(self, auth_client, payload):
        response = auth_client.get(f"/api/v1/foods?q={quote(payload)}")
        assert response.status_code == 200
        # A successful injection would return the whole table; a safe literal
        # search returns nothing, because no food is named like that.
        assert response.get_json()["data"]["pagination"]["total"] == 0

    @pytest.mark.parametrize("payload", SQL_PAYLOADS)
    def test_the_database_is_still_intact_afterwards(self, app, auth_client, payload):
        from app.extensions import db
        from app.models import Food

        with app.app_context():
            before = db.session.scalar(select(func.count()).select_from(Food))
        auth_client.get(f"/api/v1/foods?q={quote(payload)}")
        with app.app_context():
            after = db.session.scalar(select(func.count()).select_from(Food))
        assert before == after
        assert after > 0

    @pytest.mark.parametrize("payload", SQL_PAYLOADS)
    def test_the_html_search_page_survives_the_payload(self, auth_client, payload):
        response = auth_client.get(f"/foods?q={quote(payload)}")
        assert response.status_code == 200
        assert b"foods-empty-state" in response.data

    def test_a_lone_percent_sign_is_not_a_wildcard(self, auth_client):
        everything = auth_client.get("/api/v1/foods").get_json()["data"]["pagination"]["total"]
        wildcard = auth_client.get("/api/v1/foods?q=%25").get_json()["data"]["pagination"]["total"]
        assert everything > 0
        assert wildcard == 0

    def test_a_lone_underscore_is_not_a_single_character_wildcard(self, auth_client):
        assert auth_client.get("/api/v1/foods?q=_").get_json()["data"]["pagination"]["total"] == 0

    def test_the_category_filter_cannot_be_injected(self, auth_client):
        response = auth_client.get("/api/v1/foods?category=' OR 1=1 --")
        assert response.status_code == 200
        # An unknown category is ignored, so the result is the unfiltered list.
        assert response.get_json()["data"]["category"] == ""

    def test_injection_in_other_query_parameters_is_handled(self, auth_client):
        for path in (
            "/api/v1/entries?date=' OR 1=1 --",
            "/api/v1/dashboard?date='; DROP TABLE users; --",
            "/api/v1/history?end=1 OR 1=1",
            "/api/v1/history?days=1;DROP TABLE users",
        ):
            response = auth_client.get(path)
            assert response.status_code == 400, path


class TestSqlInjectionInWrites:
    def test_a_food_name_containing_sql_is_stored_literally(self, auth_client):
        payload = "'; DROP TABLE foods; --"
        response = auth_client.post(
            "/api/v1/foods",
            json={
                "name": payload, "serving_size_g": 100, "calories": 100, "carbs_g": 10,
                "protein_g": 5, "fat_g": 3, "sugar_g": 2, "fiber_g": 1, "sodium_mg": 10,
            },
        )
        assert response.status_code == 201
        assert response.get_json()["data"]["food"]["name"] == payload
        # The table still exists and still has the library in it.
        assert auth_client.get("/api/v1/foods?scope=library").get_json()["data"]["pagination"]["total"] > 0

    def test_a_note_containing_sql_is_stored_literally(self, auth_client, food_id):
        payload = "1'); DELETE FROM meal_entries WHERE 1=1; --"
        entry = auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY, "note": payload},
        ).get_json()["data"]["entry"]
        assert entry["note"] == payload
        assert auth_client.get("/api/v1/entries").get_json()["data"]["count"] == 1

    def test_an_email_containing_sql_is_rejected_by_validation(self, client):
        response = client.post(
            "/api/v1/auth/register",
            json={"name": "Injector", "email": "' OR 1=1 --@x.com", "password": "Passw0rd123"},
        )
        assert response.status_code == 400

    def test_login_cannot_be_bypassed_by_injection(self, client, app):
        from tests.conftest import create_user

        create_user(app, "target@example.test")
        for payload in ("' OR '1'='1", "target@example.test'--", "' OR 1=1 --"):
            response = client.post(
                "/api/v1/auth/login", json={"email": payload, "password": "anything"}
            )
            assert response.status_code in (400, 401)
            assert client.get("/api/v1/auth/me").status_code == 401


class TestCrossSiteScripting:
    @pytest.mark.parametrize("payload", XSS_PAYLOADS)
    def test_a_hostile_food_name_is_escaped_in_search_results(self, auth_client, payload):
        auth_client.post(
            "/api/v1/foods",
            json={
                "name": payload, "serving_size_g": 100, "calories": 100, "carbs_g": 10,
                "protein_g": 5, "fat_g": 3, "sugar_g": 2, "fiber_g": 1, "sodium_mg": 10,
            },
        )
        body = auth_client.get("/foods?scope=custom").get_data(as_text=True)
        assert_escaped(body, payload)

    @pytest.mark.parametrize("payload", XSS_PAYLOADS)
    def test_a_hostile_food_name_is_escaped_on_the_detail_page(self, auth_client, payload):
        food = auth_client.post(
            "/api/v1/foods",
            json={
                "name": payload, "serving_size_g": 100, "calories": 100, "carbs_g": 10,
                "protein_g": 5, "fat_g": 3, "sugar_g": 2, "fiber_g": 1, "sodium_mg": 10,
            },
        ).get_json()["data"]["food"]
        body = auth_client.get(f"/foods/{food['id']}").get_data(as_text=True)
        assert_escaped(body, payload)

    @pytest.mark.parametrize("payload", XSS_PAYLOADS[:4])
    def test_a_hostile_note_is_escaped_on_the_dashboard(self, auth_client, food_id, payload):
        auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY, "note": payload},
        )
        body = auth_client.get("/dashboard").get_data(as_text=True)
        assert_escaped(body, payload)

    @pytest.mark.parametrize("payload", XSS_PAYLOADS[:4])
    def test_a_hostile_name_is_escaped_on_the_profile_page(self, app, payload):
        from tests.conftest import sign_in

        response = app.test_client().post(
            "/api/v1/auth/register",
            json={"name": payload, "email": "xssname@example.test", "password": "Passw0rd123"},
        )
        if response.status_code != 201:
            pytest.skip("payload rejected by name validation, which is also acceptable")
        client = app.test_client()
        sign_in(client, "xssname@example.test")
        body = client.get("/profile").get_data(as_text=True)
        assert_escaped(body, payload)

    def test_a_hostile_search_term_is_escaped_when_echoed_back(self, auth_client):
        payload = "<script>alert('search')</script>"
        body = auth_client.get(f"/foods?q={quote(payload)}").get_data(as_text=True)
        assert "<script>alert" not in body
        assert "&lt;script&gt;" in body

    def test_the_json_api_returns_data_not_markup(self, auth_client):
        payload = "<script>alert(1)</script>"
        response = auth_client.post(
            "/api/v1/foods",
            json={
                "name": payload, "serving_size_g": 100, "calories": 100, "carbs_g": 10,
                "protein_g": 5, "fat_g": 3, "sugar_g": 2, "fiber_g": 1, "sodium_mg": 10,
            },
        )
        assert response.content_type.startswith("application/json")
        assert response.get_json()["data"]["food"]["name"] == payload

    def test_the_history_json_block_cannot_break_out_of_its_script_tag(self, auth_client, food_id):
        auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY, "note": "</script><script>alert(1)</script>"},
        )
        body = auth_client.get("/history").get_data(as_text=True)
        assert "</script><script>alert(1)</script>" not in body


class TestContentSecurityPolicy:
    def test_scripts_are_restricted_to_this_origin(self, auth_client):
        policy = auth_client.get("/dashboard").headers["Content-Security-Policy"]
        assert "script-src 'self'" in policy
        assert "script-src 'self' 'unsafe-inline'" not in policy
        assert "script-src 'self' 'unsafe-eval'" not in policy

    def test_framing_and_objects_are_forbidden(self, auth_client):
        policy = auth_client.get("/dashboard").headers["Content-Security-Policy"]
        assert "frame-ancestors 'none'" in policy
        assert "object-src 'none'" in policy

    def test_forms_can_only_post_to_this_origin(self, auth_client):
        policy = auth_client.get("/dashboard").headers["Content-Security-Policy"]
        assert "form-action 'self'" in policy

    def test_no_inline_script_blocks_are_emitted(self, auth_client, logger, food_id):
        """The policy is only credible if the templates actually comply with it."""
        logger(food_id)
        import re

        for path in ("/dashboard", "/history", "/foods", "/profile", "/about", "/login"):
            body = auth_client.get(path).get_data(as_text=True)
            for match in re.finditer(r"<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>", body, re.S):
                attrs = match.group("attrs")
                inner = match.group("body").strip()
                if 'type="application/json"' in attrs:
                    continue  # data, not executable code
                assert "src=" in attrs, f"inline script on {path}: {inner[:80]}"
                assert inner == "", f"inline script body on {path}: {inner[:80]}"

    def test_no_inline_event_handlers_are_emitted(self, auth_client, logger, food_id):
        import re

        logger(food_id)
        pattern = re.compile(r"\son(click|load|error|mouseover|submit|change|focus)\s*=", re.I)
        for path in ("/dashboard", "/history", "/foods", "/profile", "/about", "/login"):
            body = auth_client.get(path).get_data(as_text=True)
            assert not pattern.search(body), f"inline handler on {path}"
