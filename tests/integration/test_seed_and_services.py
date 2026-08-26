"""Integration tests for seeding, profile/goal services and search internals."""

from __future__ import annotations

import csv
import os

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models import Food
from app.services import food_service, seed_service, user_service

pytestmark = pytest.mark.integration

FIXTURE_CSV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures", "foods_test.csv")


@pytest.fixture(autouse=True)
def _application_context(app_ctx):
    return app_ctx


class TestSeeding:
    def test_the_fixture_library_is_loaded(self):
        assert food_service.library_size() == 36

    def test_seeding_again_updates_rather_than_duplicates(self):
        before = food_service.library_size()
        result = seed_service.seed_foods(FIXTURE_CSV)
        assert result.inserted == 0
        assert result.updated == before
        assert food_service.library_size() == before

    def test_seeding_is_idempotent_over_several_runs(self):
        for _ in range(3):
            seed_service.seed_foods(FIXTURE_CSV)
        assert food_service.library_size() == 36

    def test_a_changed_csv_updates_the_existing_row(self, tmp_path):
        rows = list(csv.DictReader(open(FIXTURE_CSV, newline="", encoding="utf-8")))
        target = next(row for row in rows if row["name"] == "Paneer")
        target["calories"] = "250"
        path = tmp_path / "changed.csv"
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

        seed_service.seed_foods(str(path))
        paneer = db.session.scalar(select(Food).where(Food.name == "Paneer"))
        assert paneer.calories == 250.0

    @pytest.mark.negative
    def test_the_database_rejects_a_seed_row_outside_the_allowed_range(self, tmp_path):
        """The schema is the last line of defence, even for our own data file."""
        from sqlalchemy.exc import IntegrityError

        rows = list(csv.DictReader(open(FIXTURE_CSV, newline="", encoding="utf-8")))
        target = next(row for row in rows if row["name"] == "Paneer")
        target["calories"] = "999"  # above the 900 kcal per 100 g ceiling
        path = tmp_path / "impossible.csv"
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

        with pytest.raises(IntegrityError):
            seed_service.seed_foods(str(path))
        db.session.rollback()

    def test_seeding_never_touches_custom_foods(self, user_factory):
        user = user_factory()
        db.session.add(
            Food(name="Untouched", owner_id=user.id, serving_size_g=50, calories=123,
                 carbs_g=10, protein_g=5, fat_g=5, sugar_g=2, fiber_g=1, sodium_mg=5)
        )
        db.session.commit()
        seed_service.seed_foods(FIXTURE_CSV)
        custom = db.session.scalar(select(Food).where(Food.name == "Untouched"))
        assert custom is not None
        assert custom.calories == 123.0

    def test_the_limit_option_loads_a_subset(self, app):
        db.session.execute(Food.__table__.delete().where(Food.owner_id.is_(None)))
        db.session.commit()
        result = seed_service.seed_foods(FIXTURE_CSV, limit=5)
        assert result.inserted == 5
        assert food_service.library_size() == 5

    def test_the_summary_reports_what_happened(self):
        result = seed_service.seed_foods(FIXTURE_CSV)
        assert "updated" in result.summary()
        assert result.total == 36

    @pytest.mark.negative
    def test_a_missing_file_raises_a_helpful_error(self):
        with pytest.raises(seed_service.SeedError) as info:
            seed_service.seed_foods("/nowhere/foods.csv")
        assert "build_dataset" in str(info.value)

    @pytest.mark.negative
    def test_a_csv_with_missing_columns_is_rejected(self, tmp_path):
        path = tmp_path / "bad.csv"
        path.write_text("name,calories\nSomething,100\n", encoding="utf-8")
        with pytest.raises(seed_service.SeedError) as info:
            seed_service.seed_foods(str(path))
        assert "missing required columns" in str(info.value)

    @pytest.mark.negative
    def test_rows_with_unreadable_numbers_are_skipped_and_reported(self):
        rows = [
            {
                "external_id": "test-bad", "name": "Bad Row", "category": "Other",
                "source": "test", "source_ref": "", "serving_description": "1",
                "serving_size_g": "not-a-number", "calories": "1", "carbs_g": "1",
                "protein_g": "1", "fat_g": "1", "sugar_g": "1", "fiber_g": "1", "sodium_mg": "1",
            }
        ]
        result = seed_service.seed_foods(FIXTURE_CSV, rows=rows)
        assert result.skipped == 1
        assert result.problems

    @pytest.mark.negative
    def test_rows_without_a_name_are_skipped(self):
        rows = [
            {
                "external_id": "", "name": "", "category": "Other", "source": "test",
                "source_ref": "", "serving_description": "1", "serving_size_g": "1",
                "calories": "1", "carbs_g": "1", "protein_g": "1", "fat_g": "1",
                "sugar_g": "1", "fiber_g": "1", "sodium_mg": "1",
            }
        ]
        assert seed_service.seed_foods(FIXTURE_CSV, rows=rows).skipped == 1


class TestSearchInternals:
    def test_like_metacharacters_are_escaped(self):
        assert food_service.escape_like("100%") == r"100\%"
        assert food_service.escape_like("a_b") == r"a\_b"
        assert food_service.escape_like(r"back\slash") == "back\\\\slash"

    def test_a_percent_sign_in_a_query_is_a_literal_search(self, user_factory):
        user = user_factory()
        db.session.add(
            Food(name="Milk 2% fat", owner_id=user.id, serving_size_g=244, calories=50,
                 carbs_g=5, protein_g=3, fat_g=2, sugar_g=5, fiber_g=0, sodium_mg=50)
        )
        db.session.commit()
        # A literal "%" must not behave like a wildcard matching everything.
        result = food_service.search_foods(user.id, query="%")
        assert result["total"] == 1
        assert result["items"][0].name == "Milk 2% fat"

    def test_an_underscore_in_a_query_is_a_literal_search(self, user_factory):
        user = user_factory()
        db.session.add(
            Food(name="snack_bar", owner_id=user.id, serving_size_g=40, calories=400,
                 carbs_g=50, protein_g=5, fat_g=18, sugar_g=30, fiber_g=3, sodium_mg=100)
        )
        db.session.commit()
        assert food_service.search_foods(user.id, query="k_b")["total"] == 1

    def test_visibility_excludes_other_users_custom_foods(self, user_factory):
        owner = user_factory()
        other = user_factory()
        db.session.add(
            Food(name="Private Snack", owner_id=owner.id, serving_size_g=40, calories=200,
                 carbs_g=20, protein_g=5, fat_g=10, sugar_g=10, fiber_g=2, sodium_mg=50)
        )
        db.session.commit()
        assert food_service.search_foods(owner.id, query="Private")["total"] == 1
        assert food_service.search_foods(other.id, query="Private")["total"] == 0

    def test_an_anonymous_search_sees_only_the_library(self, user_factory):
        user = user_factory()
        db.session.add(
            Food(name="Anon Test Food", owner_id=user.id, serving_size_g=40, calories=200,
                 carbs_g=20, protein_g=5, fat_g=10, sugar_g=10, fiber_g=2, sodium_mg=50)
        )
        db.session.commit()
        assert food_service.search_foods(None, query="Anon Test")["total"] == 0

    def test_custom_scope_without_a_user_returns_nothing(self):
        assert food_service.search_foods(None, scope="custom")["total"] == 0

    def test_available_categories_are_ordered_canonically(self, user_factory):
        from app.core.constants import FOOD_CATEGORIES

        categories = food_service.available_categories(user_factory().id)
        positions = [FOOD_CATEGORIES.index(category) for category in categories]
        assert positions == sorted(positions)

    def test_sample_foods_come_from_the_library(self):
        samples = food_service.sample_foods(limit=5)
        assert len(samples) == 5
        assert all(food.owner_id is None for food in samples)


class TestUserService:
    def test_find_by_email_is_case_insensitive(self, user_factory):
        user_factory(email="finder@example.test")
        assert user_service.find_by_email("FINDER@EXAMPLE.TEST") is not None

    def test_find_by_email_handles_blank_input(self):
        assert user_service.find_by_email("") is None

    def test_saving_a_profile_twice_updates_rather_than_duplicates(self, user_factory):
        user = user_factory()
        user_service.save_profile(user, {"age": 41})
        user_service.save_profile(user, {"age": 42})
        assert user.profile.age == 42

    def test_profile_summary_includes_the_bmi(self, user_factory):
        summary = user_service.profile_summary(user_factory())
        assert summary["bmi"] > 0
        assert summary["category"]

    def test_profile_summary_is_none_without_a_profile(self, user_factory):
        assert user_service.profile_summary(user_factory(with_profile=False)) is None

    def test_saving_goals_records_the_source(self, user_factory):
        user = user_factory()
        goal = user_service.save_goals(user, {"carbs_g": 150}, source="recommended")
        assert goal.source == "recommended"
        assert goal.carbs_g == 150

    def test_suggest_goals_uses_the_profile(self, user_factory):
        suggestion = user_service.suggest_goals(user_factory())
        assert suggestion["goals"]["calories"] >= 1200
        assert suggestion["bmr"] > 0

    @pytest.mark.negative
    def test_suggest_goals_without_a_profile_is_a_bad_request(self, user_factory):
        from app.errors import BadRequest

        with pytest.raises(BadRequest) as info:
            user_service.suggest_goals(user_factory(with_profile=False))
        assert info.value.code == "profile_required"

    def test_a_new_registration_gets_default_goals(self, user_factory):
        user = user_factory(with_goals=False, with_profile=False)
        assert user.goal is not None
        assert user.goal.calories == 2000


class TestProfileAndGoalsApi:
    def test_saving_and_reading_the_profile(self, auth_client):
        response = auth_client.put(
            "/api/v1/profile",
            json={"age": 44, "sex": "male", "height_cm": 178, "weight_kg": 82,
                  "activity_level": "active", "goal_type": "lose", "dietary_preference": "none"},
        )
        assert response.status_code == 200
        profile = auth_client.get("/api/v1/profile").get_json()["data"]["profile"]
        assert profile["age"] == 44
        assert profile["bmi"] > 0

    @pytest.mark.negative
    def test_an_invalid_profile_is_rejected(self, auth_client):
        response = auth_client.put("/api/v1/profile", json={"age": 5, "sex": "male"})
        assert response.status_code == 400

    def test_suggested_goals_can_be_applied(self, auth_client):
        suggestion = auth_client.get("/api/v1/goals/suggest").get_json()["data"]
        response = auth_client.post("/api/v1/goals/apply-suggestion")
        assert response.status_code == 200
        goals = response.get_json()["data"]["goals"]
        assert goals["calories"] == suggestion["goals"]["calories"]
        assert goals["source"] == "recommended"

    def test_goals_can_be_set_manually(self, auth_client):
        payload = {"calories": 1800, "carbs_g": 180, "protein_g": 110, "fat_g": 60,
                   "sugar_g": 45, "fiber_g": 25, "sodium_mg": 1800}
        response = auth_client.put("/api/v1/goals", json=payload)
        assert response.status_code == 200
        assert response.get_json()["data"]["goals"]["carbs_g"] == 180
        assert response.get_json()["data"]["goals"]["source"] == "custom"

    @pytest.mark.negative
    def test_goals_outside_the_bounds_are_rejected(self, auth_client):
        response = auth_client.put(
            "/api/v1/goals",
            json={"calories": 100, "carbs_g": 10, "protein_g": 1, "fat_g": 1,
                  "sugar_g": 1, "fiber_g": 1, "sodium_mg": 1},
        )
        assert response.status_code == 400
        assert len(response.get_json()["error"]["fields"]) >= 3

    def test_the_profile_page_renders_both_forms(self, auth_client):
        body = auth_client.get("/profile").get_data(as_text=True)
        assert 'data-testid="profile-form"' in body
        assert 'data-testid="goals-form"' in body
        assert 'data-testid="goal-suggestion"' in body

    def test_the_profile_form_saves(self, auth_client):
        response = auth_client.post(
            "/profile",
            data={"age": 35, "sex": "female", "height_cm": 160, "weight_kg": 55,
                  "activity_level": "light", "goal_type": "gain", "dietary_preference": "vegan"},
        )
        assert response.status_code == 302
        assert auth_client.get("/api/v1/profile").get_json()["data"]["profile"]["age"] == 35

    def test_the_profile_form_shows_field_errors(self, auth_client):
        response = auth_client.post("/profile", data={"age": 999, "sex": "x"})
        assert response.status_code == 400
        assert 'data-testid="error-age"' in response.get_data(as_text=True)

    def test_the_goals_form_saves(self, auth_client):
        response = auth_client.post(
            "/goals",
            data={"calories": 2100, "carbs_g": 210, "protein_g": 105, "fat_g": 75,
                  "sugar_g": 50, "fiber_g": 30, "sodium_mg": 2000},
        )
        assert response.status_code == 302
        assert auth_client.get("/api/v1/goals").get_json()["data"]["goals"]["calories"] == 2100

    def test_the_goals_form_shows_field_errors(self, auth_client):
        response = auth_client.post(
            "/goals",
            data={"calories": 10, "carbs_g": 210, "protein_g": 105, "fat_g": 75,
                  "sugar_g": 50, "fiber_g": 30, "sodium_mg": 2000},
        )
        assert response.status_code == 400
        assert 'data-testid="error-goal-calories"' in response.get_data(as_text=True)

    def test_applying_the_suggestion_from_the_page(self, auth_client):
        response = auth_client.post("/goals/apply-suggestion")
        assert response.status_code == 302
        assert auth_client.get("/api/v1/goals").get_json()["data"]["goals"]["source"] == "recommended"
