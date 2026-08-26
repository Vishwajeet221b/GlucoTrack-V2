"""Integration tests for the daily dashboard payload.

These verify that the assembled dashboard agrees with the pure calculations -
the point of the layering is that the web layer must not introduce its own
arithmetic.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.core.nutrition import carb_budget, sum_nutrition
from app.core.scoring import meal_balance_score

pytestmark = pytest.mark.integration

TODAY = date.today().isoformat()
YESTERDAY = (date.today() - timedelta(days=1)).isoformat()


def dashboard(client, day=TODAY):
    response = client.get(f"/api/v1/dashboard?date={day}")
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()["data"]


class TestEmptyDay:
    def test_all_totals_are_zero(self, auth_client):
        data = dashboard(auth_client)
        assert data["entry_count"] == 0
        assert data["has_entries"] is False
        assert all(value == 0.0 for value in data["totals"].values())

    def test_every_meal_block_is_present_and_empty(self, auth_client):
        data = dashboard(auth_client)
        assert [meal["meal_type"] for meal in data["meals"]] == [
            "breakfast", "lunch", "dinner", "snack"
        ]
        assert all(meal["is_empty"] for meal in data["meals"])
        assert all(meal["entry_count"] == 0 for meal in data["meals"])

    def test_the_carb_budget_is_still_reported(self, auth_client):
        budget = dashboard(auth_client)["carb_budget"]
        assert budget["target_g"] == 200.0
        assert budget["consumed_g"] == 0.0
        assert budget["percent_used"] == 0.0
        assert budget["status"] == "comfortable"

    def test_the_day_is_not_scored(self, auth_client):
        assert dashboard(auth_client)["day_balance"]["score"] is None

    def test_the_macro_split_is_zeroed(self, auth_client):
        assert dashboard(auth_client)["macro_split"]["total_kcal"] == 0.0

    def test_goal_progress_lists_every_nutrient(self, auth_client):
        rows = dashboard(auth_client)["goal_progress"]
        assert {row["key"] for row in rows} == {
            "calories", "carbs_g", "protein_g", "fat_g", "sugar_g", "fiber_g", "sodium_mg"
        }


class TestPopulatedDay:
    @pytest.fixture
    def logged_day(self, auth_client, foods, logger):
        logger(foods["Idli, steamed"], meal="breakfast", quantity=2)
        logger(foods["Chapati / roti (whole wheat)"], meal="lunch", quantity=2)
        logger(foods["Dal tadka (toor dal)"], meal="lunch", quantity=1)
        logger(foods["Almonds"], meal="snack", quantity=1)
        return dashboard(auth_client)

    def test_entry_count_and_flag(self, logged_day):
        assert logged_day["entry_count"] == 4
        assert logged_day["has_entries"] is True

    def test_totals_equal_the_sum_of_the_meal_totals(self, logged_day):
        expected = sum_nutrition([meal["totals"] for meal in logged_day["meals"]])
        for key, value in logged_day["totals"].items():
            assert value == pytest.approx(expected[key], abs=0.2)

    def test_meal_totals_equal_the_sum_of_their_entries(self, logged_day):
        for meal in logged_day["meals"]:
            expected = sum_nutrition([entry["nutrition"] for entry in meal["entries"]])
            for key, value in meal["totals"].items():
                assert value == pytest.approx(expected[key], abs=0.2)

    def test_the_carb_budget_matches_the_pure_calculation(self, logged_day):
        expected = carb_budget(logged_day["goals"]["carbs_g"], logged_day["totals"]["carbs_g"])
        for key in ("percent_used", "remaining_g", "over_by_g", "status"):
            assert logged_day["carb_budget"][key] == expected[key]

    def test_the_day_score_matches_the_pure_calculation(self, logged_day):
        expected = meal_balance_score(logged_day["totals"])
        assert logged_day["day_balance"]["score"] == expected["score"]
        assert logged_day["day_balance"]["grade"] == expected["grade"]

    def test_each_meal_carries_its_own_score(self, logged_day):
        for meal in logged_day["meals"]:
            if meal["is_empty"]:
                assert meal["balance"]["score"] is None
            else:
                assert 0 <= meal["balance"]["score"] <= 100

    def test_empty_meals_stay_empty(self, logged_day):
        dinner = next(meal for meal in logged_day["meals"] if meal["meal_type"] == "dinner")
        assert dinner["is_empty"] is True
        assert dinner["entries"] == []

    def test_goal_progress_percentages_are_consistent_with_the_totals(self, logged_day):
        goals = logged_day["goals"]
        for row in logged_day["goal_progress"]:
            expected = round(logged_day["totals"][row["key"]] / goals[row["key"]] * 100, 1)
            assert row["percent"] == pytest.approx(expected, abs=0.11)

    def test_the_macro_split_sums_to_one_hundred(self, logged_day):
        split = logged_day["macro_split"]
        total = split["carbs_percent"] + split["protein_percent"] + split["fat_percent"]
        assert total == pytest.approx(100.0, abs=0.3)

    def test_net_carbs_is_carbs_minus_fibre(self, logged_day):
        expected = round(logged_day["totals"]["carbs_g"] - logged_day["totals"]["fiber_g"], 1)
        assert logged_day["net_carbs_g"] == pytest.approx(max(0.0, expected), abs=0.1)


class TestCarbBudgetIntegration:
    def test_going_over_the_budget_flips_the_status(self, app, foods):
        from tests.conftest import _signed_in_client

        client = _signed_in_client(app, "overbudget@example.test", goals={"carbs_g": 30})
        client.post(
            "/api/v1/entries",
            json={"food_id": foods["Rice, cooked, plain"], "meal_type": "lunch",
                  "quantity": 3, "unit": "serving", "log_date": TODAY},
        )
        budget = dashboard(client)["carb_budget"]
        assert budget["is_over_budget"] is True
        assert budget["status"] == "over_budget"
        assert budget["over_by_g"] > 0
        assert budget["remaining_g"] == 0.0

    def test_the_budget_responds_to_a_goal_change(self, auth_client, logger, foods):
        logger(foods["Rice, cooked, plain"], quantity=1)
        before = dashboard(auth_client)["carb_budget"]["percent_used"]
        auth_client.put(
            "/api/v1/goals",
            json={"calories": 1200, "carbs_g": 60, "protein_g": 60, "fat_g": 40,
                  "sugar_g": 20, "fiber_g": 17, "sodium_mg": 1500},
        )
        after = dashboard(auth_client)["carb_budget"]["percent_used"]
        assert after > before

    def test_a_user_without_goals_gets_no_budget(self, app, foods):
        from app.extensions import db
        from app.models import User
        from tests.conftest import create_user

        user_id, email = create_user(app, "nogoals@example.test", with_goals=False)
        with app.app_context():
            user = db.session.get(User, user_id)
            db.session.delete(user.goal)
            db.session.commit()
        client = app.test_client()
        from tests.conftest import sign_in

        sign_in(client, email)
        data = dashboard(client)
        assert data["carb_budget"] is None
        assert data["goals"] is None
        assert data["goal_progress"] == []


class TestDateHandling:
    def test_a_different_date_shows_a_different_day(self, auth_client, logger, food_id):
        logger(food_id, day=date.today() - timedelta(days=1))
        assert dashboard(auth_client, TODAY)["entry_count"] == 0
        assert dashboard(auth_client, YESTERDAY)["entry_count"] == 1

    def test_the_date_label_is_human_readable(self, auth_client):
        data = dashboard(auth_client)
        assert data["date"] == TODAY
        assert str(date.today().year) in data["date_label"]
        assert data["is_today"] is True

    @pytest.mark.negative
    @pytest.mark.parametrize("value", ["19-08-2026", "yesterday", "2026-02-31", ""])
    def test_a_bad_date_parameter_is_handled(self, auth_client, value):
        response = auth_client.get(f"/api/v1/dashboard?date={value}")
        # A blank value falls back to today; a malformed one is a 400.
        assert response.status_code in (200, 400)
        if response.status_code == 400:
            assert response.get_json()["error"]["code"] == "invalid_date"

    def test_a_future_date_is_reported_as_empty_rather_than_refused(self, auth_client):
        future = (date.today() + timedelta(days=3)).isoformat()
        data = dashboard(auth_client, future)
        assert data["entry_count"] == 0


class TestDashboardPage:
    def test_the_page_renders_the_budget_and_the_meals(self, auth_client, logger, food_id):
        logger(food_id, meal="lunch", quantity=2)
        body = auth_client.get("/dashboard").get_data(as_text=True)
        assert 'data-testid="carb-gauge"' in body
        assert 'data-testid="carb-percent"' in body
        assert 'data-testid="meal-lunch"' in body
        assert "Chapati / roti (whole wheat)" in body

    def test_the_page_shows_an_empty_state(self, auth_client):
        body = auth_client.get("/dashboard").get_data(as_text=True)
        assert 'data-testid="dashboard-empty-state"' in body

    def test_the_page_requires_a_session(self, client):
        response = client.get("/dashboard")
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]

    def test_a_bad_date_falls_back_to_today_with_a_warning(self, auth_client):
        response = auth_client.get("/dashboard?date=rubbish", follow_redirects=True)
        assert response.status_code == 200
        assert b"flash-warning" in response.data

    def test_a_future_date_falls_back_to_today(self, auth_client):
        future = (date.today() + timedelta(days=5)).isoformat()
        body = auth_client.get(f"/dashboard?date={future}").get_data(as_text=True)
        assert f'value="{TODAY}"' in body

    def test_the_next_day_link_is_absent_on_today(self, auth_client):
        body = auth_client.get("/dashboard").get_data(as_text=True)
        assert 'data-testid="next-day-disabled"' in body

    def test_the_next_day_link_appears_on_a_past_day(self, auth_client):
        body = auth_client.get(f"/dashboard?date={YESTERDAY}").get_data(as_text=True)
        assert 'data-testid="next-day"' in body


class TestScoreEndpoint:
    """The score endpoint exposes the pure function over HTTP for direct testing."""

    def test_scoring_arbitrary_totals(self, auth_client):
        response = auth_client.get(
            "/api/v1/score?calories=500&carbs_g=62.5&protein_g=25&fat_g=16.67"
            "&sugar_g=8&fiber_g=7.5&sodium_mg=400"
        )
        assert response.status_code == 200
        assert response.get_json()["data"]["score"] >= 95

    def test_missing_parameters_default_to_zero(self, auth_client):
        data = auth_client.get("/api/v1/score?calories=0").get_json()["data"]
        assert data["scorable"] is False

    @pytest.mark.negative
    def test_a_negative_value_is_rejected(self, auth_client):
        response = auth_client.get("/api/v1/score?calories=100&protein_g=-5")
        assert response.status_code == 400
        assert response.get_json()["error"]["code"] == "negative_value"

    @pytest.mark.negative
    def test_a_non_numeric_value_is_rejected(self, auth_client):
        assert auth_client.get("/api/v1/score?calories=lots").status_code == 400
