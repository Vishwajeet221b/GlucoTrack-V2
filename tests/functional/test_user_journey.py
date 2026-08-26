"""Functional / system tests: complete user journeys through the HTTP layer.

Each test here is a scenario a person would recognise, exercised end to end
through the real routes, real services, real calculations and a real database.
The only thing replaced is the browser.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

import pytest

from tests.conftest import DEFAULT_PASSWORD

pytestmark = [pytest.mark.functional, pytest.mark.regression]

CSRF_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')
TODAY = date.today().isoformat()


class TestNewUserJourney:
    """Register, set up a profile, log a day of food, check the dashboard."""

    def test_the_whole_first_session(self, app):
        client = app.test_client()

        # 1. The landing page invites registration.
        landing = client.get("/")
        assert landing.status_code == 200
        assert b"hero-register" in landing.data

        # 2. Register. The user is signed in and sent to the profile page.
        response = client.post(
            "/register",
            data={
                "name": "Journey User",
                "email": "journey@example.test",
                "password": DEFAULT_PASSWORD,
                "confirm_password": DEFAULT_PASSWORD,
            },
            follow_redirects=True,
        )
        assert response.status_code == 200
        assert b"profile-heading" in response.data

        # 3. A brand-new account already has usable default goals, so the
        #    dashboard and the carbohydrate budget work immediately.
        dashboard = client.get("/api/v1/dashboard").get_json()["data"]
        assert dashboard["carb_budget"]["target_g"] > 0
        assert dashboard["entry_count"] == 0

        # 4. Fill in the profile and take the recommended goals.
        client.post(
            "/profile",
            data={
                "age": 27, "sex": "female", "height_cm": 163, "weight_kg": 58,
                "activity_level": "moderate", "goal_type": "maintain",
                "dietary_preference": "vegetarian",
            },
        )
        suggestion = client.get("/api/v1/goals/suggest").get_json()["data"]
        client.post("/goals/apply-suggestion")
        goals = client.get("/api/v1/goals").get_json()["data"]["goals"]
        assert goals["calories"] == suggestion["goals"]["calories"]
        assert goals["source"] == "recommended"

        # 5. Search for breakfast, and log it.
        idli = client.get("/api/v1/foods?q=idli").get_json()["data"]["items"][0]
        client.post(
            "/api/v1/entries",
            json={"food_id": idli["id"], "meal_type": "breakfast", "quantity": 2,
                  "unit": "serving", "log_date": TODAY},
        )

        # 6. Log lunch: two rotis and a bowl of dal.
        for term, quantity in (("chapati", 2), ("dal tadka", 1)):
            food = client.get(f"/api/v1/foods?q={term}").get_json()["data"]["items"][0]
            client.post(
                "/api/v1/entries",
                json={"food_id": food["id"], "meal_type": "lunch", "quantity": quantity,
                      "unit": "serving", "log_date": TODAY},
            )

        # 7. The dashboard now reflects all three items.
        dashboard = client.get("/api/v1/dashboard").get_json()["data"]
        assert dashboard["entry_count"] == 3
        assert dashboard["totals"]["carbs_g"] > 0
        assert dashboard["carb_budget"]["percent_used"] > 0
        assert dashboard["day_balance"]["score"] is not None

        breakfast = next(meal for meal in dashboard["meals"] if meal["meal_type"] == "breakfast")
        lunch = next(meal for meal in dashboard["meals"] if meal["meal_type"] == "lunch")
        assert breakfast["entry_count"] == 1
        assert lunch["entry_count"] == 2

        # 8. The rendered page shows the same numbers.
        page = client.get("/dashboard").get_data(as_text=True)
        assert 'data-testid="carb-gauge"' in page
        assert str(int(dashboard["carb_budget"]["percent_used"])) in page

        # 9. Signing out protects the data again.
        token = CSRF_RE.search(page)
        client.post("/logout", data={"csrf_token": token.group(1) if token else ""})
        assert client.get("/dashboard").status_code == 302


class TestCarbohydrateBudgetJourney:
    """Watch the budget move through its status bands as food is added."""

    def test_the_budget_moves_through_its_bands(self, app, foods):
        from tests.conftest import _signed_in_client

        client = _signed_in_client(app, "budget@example.test", goals={"carbs_g": 100})

        def status():
            return client.get("/api/v1/dashboard").get_json()["data"]["carb_budget"]

        assert status()["status"] == "comfortable"
        assert status()["remaining_g"] == 100.0

        rice = foods["Rice, cooked, plain"]
        # Work out portion sizes from the food itself rather than hard-coding
        # grams, so the test states its intent and survives a dataset rebuild.
        per_100g = client.get(f"/api/v1/foods/{rice}").get_json()["data"]["food"]["per_100g"]["carbs_g"]

        def log_grams_of_carbohydrate(grams, meal):
            portion = round(grams / per_100g * 100, 1)
            response = client.post(
                "/api/v1/entries",
                json={"food_id": rice, "meal_type": meal, "quantity": portion,
                      "unit": "g", "log_date": TODAY},
            )
            assert response.status_code == 201, response.get_data(as_text=True)
            return response.get_json()["data"]["entry"]["id"]

        entries = [log_grams_of_carbohydrate(50, "breakfast")]  # 50 of 100 g
        assert status()["status"] == "comfortable"

        entries.append(log_grams_of_carbohydrate(30, "lunch"))  # 80 of 100 g
        assert status()["status"] == "on_track"

        entries.append(log_grams_of_carbohydrate(15, "dinner"))  # 95 of 100 g
        assert status()["status"] == "near_limit"

        log_grams_of_carbohydrate(20, "snack")  # 115 of 100 g
        over = status()
        assert over["status"] == "over_budget"
        assert over["is_over_budget"] is True
        assert over["over_by_g"] > 0
        assert over["remaining_g"] == 0.0
        assert over["percent_used"] > 100

        # Removing food brings the budget back down.
        client.delete(f"/api/v1/entries/{entries[0]}")
        assert status()["percent_used"] < over["percent_used"]

    def test_raising_the_goal_relieves_the_budget(self, app, foods):
        from tests.conftest import _signed_in_client

        client = _signed_in_client(app, "raise@example.test", goals={"carbs_g": 40})
        client.post(
            "/api/v1/entries",
            json={"food_id": foods["Rice, cooked, plain"], "meal_type": "lunch",
                  "quantity": 2, "unit": "serving", "log_date": TODAY},
        )
        assert client.get("/api/v1/dashboard").get_json()["data"]["carb_budget"]["is_over_budget"] is True

        client.put(
            "/api/v1/goals",
            json={"calories": 2000, "carbs_g": 250, "protein_g": 100, "fat_g": 70,
                  "sugar_g": 50, "fiber_g": 28, "sodium_mg": 2000},
        )
        assert client.get("/api/v1/dashboard").get_json()["data"]["carb_budget"]["is_over_budget"] is False


class TestCustomFoodJourney:
    def test_create_log_edit_and_delete_a_custom_food(self, auth_client):
        response = auth_client.post(
            "/foods/new",
            data={
                "name": "Family Rajma", "category": "Indian Dishes",
                "serving_description": "1 katori", "serving_size_g": 180,
                "calories": 120, "carbs_g": 16, "protein_g": 6,
                "fat_g": 3, "sugar_g": 2, "fiber_g": 5, "sodium_mg": 300,
            },
            follow_redirects=True,
        )
        assert response.status_code == 200
        assert b"Family Rajma" in response.data

        found = auth_client.get("/api/v1/foods?q=rajma&scope=custom").get_json()["data"]
        assert found["pagination"]["total"] == 1
        food_id = found["items"][0]["id"]

        entry = auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "dinner", "quantity": 1,
                  "unit": "serving", "log_date": TODAY},
        ).get_json()["data"]["entry"]
        assert entry["grams"] == 180.0
        assert entry["nutrition"]["carbs_g"] == pytest.approx(16 * 1.8, abs=0.1)

        # It cannot be deleted while it is in use.
        assert auth_client.delete(f"/api/v1/foods/{food_id}").status_code == 409

        # Editing it changes the numbers on the existing entry too, because
        # nutrition is derived rather than copied.
        auth_client.post(
            f"/foods/{food_id}/edit",
            data={
                "name": "Family Rajma", "category": "Indian Dishes",
                "serving_description": "1 katori", "serving_size_g": 180,
                "calories": 140, "carbs_g": 20, "protein_g": 7,
                "fat_g": 3, "sugar_g": 2, "fiber_g": 6, "sodium_mg": 300,
            },
        )
        updated = auth_client.get(f"/api/v1/entries/{entry['id']}").get_json()["data"]["entry"]
        assert updated["nutrition"]["carbs_g"] == pytest.approx(20 * 1.8, abs=0.1)

        auth_client.delete(f"/api/v1/entries/{entry['id']}")
        assert auth_client.delete(f"/api/v1/foods/{food_id}").status_code == 200
        assert auth_client.get("/api/v1/foods?scope=custom").get_json()["data"]["pagination"]["total"] == 0


class TestWeeklyProgressJourney:
    def test_a_week_of_logging_shows_up_on_the_progress_page(self, auth_client, foods):
        rice = foods["Rice, cooked, plain"]
        roti = foods["Chapati / roti (whole wheat)"]

        for offset in range(7):
            if offset == 3:
                continue  # deliberately skip a day, to prove gaps are handled
            day = (date.today() - timedelta(days=offset)).isoformat()
            auth_client.post(
                "/api/v1/entries",
                json={"food_id": rice, "meal_type": "lunch", "quantity": 1,
                      "unit": "serving", "log_date": day},
            )
            auth_client.post(
                "/api/v1/entries",
                json={"food_id": roti, "meal_type": "dinner", "quantity": 2,
                      "unit": "serving", "log_date": day},
            )

        data = auth_client.get("/api/v1/history").get_json()["data"]
        assert data["summary"]["days_logged"] == 6
        assert data["summary"]["days_in_window"] == 7
        skipped = (date.today() - timedelta(days=3)).isoformat()
        skipped_entry = next(item for item in data["series"] if item["date"] == skipped)
        assert skipped_entry["logged"] is False
        assert skipped_entry["totals"]["carbs_g"] == 0.0

        page = auth_client.get("/history").get_data(as_text=True)
        assert 'data-testid="history-table"' in page
        assert f'data-testid="history-row-{skipped}"' in page
        assert "Nothing logged" in page

    def test_the_progress_page_and_the_api_agree(self, auth_client, foods, logger):
        logger(foods["Rice, cooked, plain"], quantity=1)
        data = auth_client.get("/api/v1/history").get_json()["data"]
        page = auth_client.get("/history").get_data(as_text=True)
        today_entry = next(item for item in data["series"] if item["date"] == TODAY)
        assert f'data-testid="history-carbs-{TODAY}"' in page
        assert str(today_entry["totals"]["carbs_g"]) in page


class TestEditingJourney:
    def test_correcting_a_portion_updates_every_derived_number(self, auth_client, food_id):
        entry = auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY},
        ).get_json()["data"]["entry"]

        before = auth_client.get("/api/v1/dashboard").get_json()["data"]
        auth_client.post(
            f"/entries/{entry['id']}/edit",
            data={"meal_type": "lunch", "quantity": 3, "unit": "serving", "log_date": TODAY},
        )
        after = auth_client.get("/api/v1/dashboard").get_json()["data"]

        assert after["totals"]["carbs_g"] == pytest.approx(before["totals"]["carbs_g"] * 3, abs=0.4)
        assert after["carb_budget"]["percent_used"] > before["carb_budget"]["percent_used"]
        assert after["entry_count"] == 1

    def test_moving_an_entry_to_another_meal_moves_the_meal_totals(self, auth_client, food_id):
        entry = auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY},
        ).get_json()["data"]["entry"]
        auth_client.put(
            f"/api/v1/entries/{entry['id']}",
            json={"meal_type": "dinner", "quantity": 1, "unit": "serving", "log_date": TODAY},
        )
        meals = {
            meal["meal_type"]: meal
            for meal in auth_client.get("/api/v1/dashboard").get_json()["data"]["meals"]
        }
        assert meals["lunch"]["is_empty"] is True
        assert meals["dinner"]["entry_count"] == 1

    def test_moving_an_entry_to_another_day_moves_it_off_the_dashboard(self, auth_client, food_id):
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        entry = auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY},
        ).get_json()["data"]["entry"]
        auth_client.put(
            f"/api/v1/entries/{entry['id']}",
            json={"meal_type": "lunch", "quantity": 1, "unit": "serving", "log_date": yesterday},
        )
        assert auth_client.get(f"/api/v1/dashboard?date={TODAY}").get_json()["data"]["entry_count"] == 0
        assert auth_client.get(f"/api/v1/dashboard?date={yesterday}").get_json()["data"]["entry_count"] == 1


class TestTwoUsersAreIsolated:
    def test_each_user_only_sees_their_own_day(self, auth_client, second_client, foods):
        auth_client.post(
            "/api/v1/entries",
            json={"food_id": foods["Paneer"], "meal_type": "dinner", "quantity": 1,
                  "unit": "serving", "log_date": TODAY},
        )
        assert auth_client.get("/api/v1/dashboard").get_json()["data"]["entry_count"] == 1
        assert second_client.get("/api/v1/dashboard").get_json()["data"]["entry_count"] == 0

    def test_each_user_has_their_own_goals(self, auth_client, second_client):
        auth_client.put(
            "/api/v1/goals",
            json={"calories": 1500, "carbs_g": 150, "protein_g": 90, "fat_g": 50,
                  "sugar_g": 35, "fiber_g": 21, "sodium_mg": 1500},
        )
        assert auth_client.get("/api/v1/goals").get_json()["data"]["goals"]["carbs_g"] == 150
        assert second_client.get("/api/v1/goals").get_json()["data"]["goals"]["carbs_g"] == 200
