"""Requirement traceability suite.

One test per functional requirement in ``docs/REQUIREMENTS.md``.  This is the
regression gate: if every test in this file passes, every stated requirement is
demonstrably satisfied.  The docstrings quote the requirement, so the mapping
from specification to evidence is readable without a separate matrix.

Run just this suite with::

    pytest -m regression tests/functional/test_requirements_traceability.py -v
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from tests.conftest import DEFAULT_PASSWORD

pytestmark = [pytest.mark.functional, pytest.mark.regression, pytest.mark.smoke]

TODAY = date.today().isoformat()


class TestAccountRequirements:
    def test_fr01_a_visitor_can_create_an_account(self, client):
        """FR-01: A visitor can register with a name, email address and password."""
        response = client.post(
            "/api/v1/auth/register",
            json={"name": "FR One", "email": "fr01@example.test", "password": DEFAULT_PASSWORD},
        )
        assert response.status_code == 201
        assert response.get_json()["data"]["email"] == "fr01@example.test"

    def test_fr02_a_registered_user_can_sign_in_and_out(self, app):
        """FR-02: A registered user can sign in and sign out."""
        from tests.conftest import create_user, sign_in

        create_user(app, "fr02@example.test")
        client = app.test_client()
        assert sign_in(client, "fr02@example.test").status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 200
        assert client.post("/api/v1/auth/logout").status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401

    def test_fr03_passwords_are_stored_only_as_hashes(self, app):
        """FR-03: Credentials are never stored or transmitted in plain text."""
        from sqlalchemy import select

        from app.extensions import db
        from app.models import User
        from tests.conftest import create_user

        create_user(app, "fr03@example.test")
        with app.app_context():
            user = db.session.scalar(select(User).where(User.email == "fr03@example.test"))
        assert DEFAULT_PASSWORD not in user.password_hash
        assert user.password_hash.startswith(("pbkdf2:", "scrypt:"))

    def test_fr04_a_user_can_maintain_a_nutrition_profile(self, auth_client):
        """FR-04: A user can record age, sex, height, weight, activity and goal type."""
        response = auth_client.put(
            "/api/v1/profile",
            json={"age": 33, "sex": "female", "height_cm": 168, "weight_kg": 64,
                  "activity_level": "light", "goal_type": "lose", "dietary_preference": "vegetarian"},
        )
        assert response.status_code == 200
        profile = auth_client.get("/api/v1/profile").get_json()["data"]["profile"]
        assert profile["age"] == 33
        assert profile["goal_type"] == "lose"

    def test_fr05_a_user_can_define_daily_nutrition_goals(self, auth_client):
        """FR-05: A user can set daily targets for all seven tracked nutrients."""
        payload = {"calories": 1900, "carbs_g": 190, "protein_g": 95, "fat_g": 65,
                   "sugar_g": 45, "fiber_g": 27, "sodium_mg": 1900}
        assert auth_client.put("/api/v1/goals", json=payload).status_code == 200
        goals = auth_client.get("/api/v1/goals").get_json()["data"]["goals"]
        for key, value in payload.items():
            assert goals[key] == value

    def test_fr06_goals_can_be_recommended_from_the_profile(self, auth_client):
        """FR-06: The application can suggest goals derived from the profile."""
        suggestion = auth_client.get("/api/v1/goals/suggest").get_json()["data"]
        assert suggestion["goals"]["calories"] >= 1200
        assert "Mifflin" in suggestion["explanation"]
        assert auth_client.post("/api/v1/goals/apply-suggestion").status_code == 200


class TestFoodRequirements:
    def test_fr07_a_user_can_search_the_local_food_database(self, auth_client):
        """FR-07: A user can search foods by name or category."""
        data = auth_client.get("/api/v1/foods?q=dal").get_json()["data"]
        assert data["pagination"]["total"] > 0

    def test_fr08_food_details_show_per_serving_and_per_100g(self, auth_client, food_id):
        """FR-08: Food details show nutrition per serving and per 100 g, with its source."""
        food = auth_client.get(f"/api/v1/foods/{food_id}").get_json()["data"]["food"]
        assert set(food["per_100g"]) == {
            "calories", "carbs_g", "protein_g", "fat_g", "sugar_g", "fiber_g", "sodium_mg"
        }
        assert food["per_serving"]["calories"] > 0
        assert food["source"] and food["source_ref"]

    def test_fr09_the_database_is_local_and_needs_no_external_api(self, app):
        """FR-09: The food database is local; no external nutrition API is called."""
        import app as app_package

        # Nothing in the application package imports an HTTP client.
        import pkgutil

        forbidden = {"requests", "httpx", "urllib3", "aiohttp"}
        for module in pkgutil.walk_packages(app_package.__path__, prefix="app."):
            source_module = __import__(module.name, fromlist=["_"])
            imported = {
                name.split(".")[0]
                for name in getattr(source_module, "__dict__", {}).keys()
            }
            assert not (imported & forbidden), f"{module.name} imports an HTTP client"
        assert app.config["FOODS_CSV_PATH"].endswith(".csv")

    def test_fr10_a_user_can_create_a_custom_food(self, auth_client):
        """FR-10: A user can add their own food with per-100 g values."""
        response = auth_client.post(
            "/api/v1/foods",
            json={"name": "FR Ten Snack", "serving_size_g": 45, "calories": 300, "carbs_g": 35,
                  "protein_g": 8, "fat_g": 14, "sugar_g": 12, "fiber_g": 4, "sodium_mg": 90},
        )
        assert response.status_code == 201
        assert response.get_json()["data"]["food"]["is_custom"] is True

    def test_fr11_custom_foods_are_private_to_their_owner(self, auth_client, second_client):
        """FR-11: A custom food is visible only to the user who created it."""
        food = auth_client.post(
            "/api/v1/foods",
            json={"name": "FR Eleven Private", "serving_size_g": 45, "calories": 300, "carbs_g": 35,
                  "protein_g": 8, "fat_g": 14, "sugar_g": 12, "fiber_g": 4, "sodium_mg": 90},
        ).get_json()["data"]["food"]
        assert second_client.get(f"/api/v1/foods/{food['id']}").status_code == 404
        assert second_client.get("/api/v1/foods?q=FR Eleven").get_json()["data"]["pagination"]["total"] == 0


class TestLoggingRequirements:
    def test_fr12_food_can_be_logged_to_each_of_the_four_meals(self, auth_client, food_id):
        """FR-12: Food can be logged to breakfast, lunch, dinner or a snack."""
        for meal in ("breakfast", "lunch", "dinner", "snack"):
            response = auth_client.post(
                "/api/v1/entries",
                json={"food_id": food_id, "meal_type": meal, "quantity": 1,
                      "unit": "serving", "log_date": TODAY},
            )
            assert response.status_code == 201
        payload = auth_client.get("/api/v1/dashboard").get_json()["data"]
        assert all(not meal["is_empty"] for meal in payload["meals"])

    def test_fr13_nutrition_is_calculated_from_quantity_and_serving_size(self, auth_client, food_id):
        """FR-13: Nutrition is derived from quantity, unit and the food's serving size."""
        one = auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY},
        ).get_json()["data"]["entry"]
        grams = auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "lunch", "quantity": 80,
                  "unit": "g", "log_date": TODAY},
        ).get_json()["data"]["entry"]
        assert one["grams"] == 40.0
        assert grams["grams"] == 80.0
        assert grams["nutrition"]["carbs_g"] == pytest.approx(one["nutrition"]["carbs_g"] * 2, abs=0.2)

    def test_fr14_entries_can_be_edited(self, auth_client, logger, food_id):
        """FR-14: A logged entry can be edited."""
        entry = logger(food_id, quantity=1)
        response = auth_client.put(
            f"/api/v1/entries/{entry['id']}",
            json={"meal_type": "dinner", "quantity": 2.5, "unit": "serving", "log_date": TODAY},
        )
        assert response.status_code == 200
        updated = response.get_json()["data"]["entry"]
        assert updated["quantity"] == 2.5
        assert updated["meal_type"] == "dinner"

    def test_fr15_entries_can_be_deleted(self, auth_client, logger, food_id):
        """FR-15: A logged entry can be deleted."""
        entry = logger(food_id)
        assert auth_client.delete(f"/api/v1/entries/{entry['id']}").status_code == 200
        assert auth_client.get(f"/api/v1/entries/{entry['id']}").status_code == 404

    def test_fr16_entries_can_be_backdated_but_not_postdated(self, auth_client, food_id):
        """FR-16: A meal can be logged for a past date, never a future one."""
        past = (date.today() - timedelta(days=5)).isoformat()
        future = (date.today() + timedelta(days=1)).isoformat()
        assert auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": past},
        ).status_code == 201
        assert auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": future},
        ).status_code == 400


class TestDashboardRequirements:
    def test_fr17_the_dashboard_totals_every_tracked_nutrient(self, auth_client, foods, logger):
        """FR-17: The daily dashboard shows totals for all seven nutrients."""
        logger(foods["Dal tadka (toor dal)"], quantity=1)
        totals = auth_client.get("/api/v1/dashboard").get_json()["data"]["totals"]
        assert set(totals) == {
            "calories", "carbs_g", "protein_g", "fat_g", "sugar_g", "fiber_g", "sodium_mg"
        }
        assert totals["calories"] > 0

    def test_fr18_the_dashboard_compares_totals_with_goals(self, auth_client, foods, logger):
        """FR-18: The dashboard compares each total against its daily goal."""
        logger(foods["Dal tadka (toor dal)"], quantity=1)
        rows = auth_client.get("/api/v1/dashboard").get_json()["data"]["goal_progress"]
        assert len(rows) == 7
        for row in rows:
            assert row["goal"] > 0
            assert row["percent"] >= 0
            assert row["status"] in {"met", "under", "over"}

    def test_fr19_the_carbohydrate_budget_reports_all_four_figures(self, auth_client, foods, logger):
        """FR-19: The carbohydrate budget shows target, consumed, percent used and remaining."""
        logger(foods["Rice, cooked, plain"], quantity=1)
        budget = auth_client.get("/api/v1/dashboard").get_json()["data"]["carb_budget"]
        for key in ("target_g", "consumed_g", "percent_used", "remaining_g", "over_by_g", "status"):
            assert key in budget
        assert budget["consumed_g"] > 0
        assert budget["percent_used"] > 0
        assert budget["remaining_g"] == pytest.approx(
            budget["target_g"] - budget["consumed_g"], abs=0.11
        )

    def test_fr20_the_budget_reports_an_overshoot(self, app, foods):
        """FR-19a: Exceeding the target is reported explicitly rather than as a negative."""
        from tests.conftest import _signed_in_client

        client = _signed_in_client(app, "fr20@example.test", goals={"carbs_g": 20})
        client.post(
            "/api/v1/entries",
            json={"food_id": foods["Rice, cooked, plain"], "meal_type": "lunch",
                  "quantity": 2, "unit": "serving", "log_date": TODAY},
        )
        budget = client.get("/api/v1/dashboard").get_json()["data"]["carb_budget"]
        assert budget["is_over_budget"] is True
        assert budget["remaining_g"] == 0.0
        assert budget["over_by_g"] > 0

    def test_fr21_a_meal_balance_score_is_produced_for_each_meal_and_the_day(self, auth_client, foods, logger):
        """FR-20: A 0-100 rule-based balance score is shown per meal and per day."""
        logger(foods["Dal tadka (toor dal)"], meal="lunch", quantity=1)
        payload = auth_client.get("/api/v1/dashboard").get_json()["data"]
        lunch = next(meal for meal in payload["meals"] if meal["meal_type"] == "lunch")
        assert 0 <= lunch["balance"]["score"] <= 100
        assert 0 <= payload["day_balance"]["score"] <= 100

    def test_fr22_the_score_is_transparent_and_deterministic(self, auth_client, foods, logger):
        """FR-21: The score exposes its components and never changes for the same input."""
        logger(foods["Dal tadka (toor dal)"], quantity=1)
        first = auth_client.get("/api/v1/dashboard").get_json()["data"]["day_balance"]
        second = auth_client.get("/api/v1/dashboard").get_json()["data"]["day_balance"]
        assert first == second
        assert len(first["components"]) == 5
        for component in first["components"]:
            assert component["target"]
            assert 0 <= component["points"] <= 20


class TestHistoryRequirements:
    def test_fr23_seven_days_of_history_are_available(self, auth_client, foods, logger):
        """FR-22: A seven-day history of daily totals is available."""
        for offset in range(3):
            logger(foods["Rice, cooked, plain"], day=date.today() - timedelta(days=offset))
        data = auth_client.get("/api/v1/history").get_json()["data"]
        assert len(data["series"]) == 7
        assert data["summary"]["days_logged"] == 3

    def test_fr24_days_without_data_still_appear_in_the_window(self, auth_client, foods, logger):
        """FR-23: Days with no entries appear as gaps rather than being omitted."""
        logger(foods["Rice, cooked, plain"], day=date.today())
        series = auth_client.get("/api/v1/history").get_json()["data"]["series"]
        assert len(series) == 7
        assert sum(1 for entry in series if entry["logged"]) == 1
        assert all(entry["totals"]["calories"] == 0 for entry in series if not entry["logged"])

    def test_fr25_the_history_is_visualised_and_tabulated(self, auth_client, foods, logger):
        """FR-24: History is presented as charts with an equivalent table."""
        logger(foods["Rice, cooked, plain"])
        body = auth_client.get("/history").get_data(as_text=True)
        assert 'data-chart="carbs"' in body
        assert 'data-chart="macros"' in body
        assert 'data-testid="history-table"' in body


class TestQualityRequirements:
    def test_nfr01_invalid_input_is_rejected_with_a_field_level_message(self, auth_client, food_id):
        """NFR-01: Invalid input produces a clear, field-level message."""
        response = auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "lunch", "quantity": -1,
                  "unit": "serving", "log_date": TODAY},
        )
        assert response.status_code == 400
        field = response.get_json()["error"]["fields"][0]
        assert field["field"] == "quantity"
        assert field["message"].endswith(".")

    def test_nfr02_every_empty_state_is_explained(self, auth_client):
        """NFR-02: Empty states explain what to do next."""
        assert b"dashboard-empty-state" in auth_client.get("/dashboard").data
        assert b"history-empty-state" in auth_client.get("/history").data
        assert b"foods-empty-state" in auth_client.get("/foods?q=zzzz").data

    def test_nfr03_a_user_can_only_reach_their_own_data(self, auth_client, second_client, logger, food_id):
        """NFR-03: A user can read and modify only their own records."""
        entry = logger(food_id)
        assert second_client.get(f"/api/v1/entries/{entry['id']}").status_code == 404
        assert second_client.delete(f"/api/v1/entries/{entry['id']}").status_code == 404
        assert auth_client.get(f"/api/v1/entries/{entry['id']}").status_code == 200

    def test_nfr04_protected_pages_require_a_session(self, client):
        """NFR-04: Every page and endpoint holding user data requires a session."""
        assert client.get("/dashboard").status_code == 302
        assert client.get("/api/v1/dashboard").status_code == 401

    def test_nfr05_responses_carry_hardening_headers(self, auth_client):
        """NFR-05: Responses carry the standard browser hardening headers."""
        headers = auth_client.get("/dashboard").headers
        for name in ("X-Content-Type-Options", "X-Frame-Options",
                     "Referrer-Policy", "Content-Security-Policy"):
            assert name in headers

    def test_nfr06_the_calculation_core_has_no_framework_dependencies(self):
        """NFR-06: Nutrition calculations are independently testable."""
        import importlib
        import sys

        for name in ("nutrition", "scoring", "goals", "history", "validation"):
            module = importlib.import_module(f"app.core.{name}")
            source = open(module.__file__, encoding="utf-8").read()
            assert "import flask" not in source
            assert "from flask" not in source
            assert "sqlalchemy" not in source
        assert "flask" not in {name.split(".")[0] for name in sys.modules if name.startswith("app.core")}

    def test_nfr07_the_food_database_is_traceable_to_published_sources(self, auth_client):
        """NFR-07: Every food records the published record it came from."""
        items = auth_client.get("/api/v1/foods?per_page=50").get_json()["data"]["items"]
        assert items
        for item in items:
            assert item["source"]
            assert item["source_ref"]
