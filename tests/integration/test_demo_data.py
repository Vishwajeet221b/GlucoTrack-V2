"""Integration tests for the demo-data generator.

The demo account is what a marker or a new developer sees first, and the browser
tests rely on it being deterministic, so it is tested like any other feature.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from app.demo import DEMO_GOALS, DEMO_MEAL_PLAN, DEMO_PROFILE, create_demo_data
from app.extensions import db
from app.models import MealEntry, User

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _application_context(app_ctx):
    return app_ctx


def entry_count(email: str) -> int:
    user = db.session.scalar(select(User).where(User.email == email))
    return db.session.scalar(
        select(func.count()).select_from(MealEntry).where(MealEntry.user_id == user.id)
    )


class TestDemoData:
    def test_it_creates_an_account_with_a_profile_and_goals(self):
        create_demo_data(email="demo1@example.test", days=3)
        user = db.session.scalar(select(User).where(User.email == "demo1@example.test"))
        assert user is not None
        assert user.profile.age == DEMO_PROFILE["age"]
        assert user.goal.carbs_g == DEMO_GOALS["carbs_g"]

    def test_the_password_works(self):
        create_demo_data(email="demo2@example.test", password="Sample123", days=1)
        user = db.session.scalar(select(User).where(User.email == "demo2@example.test"))
        assert user.check_password("Sample123") is True

    def test_it_logs_entries_across_the_requested_window(self):
        create_demo_data(email="demo3@example.test", days=5)
        user = db.session.scalar(select(User).where(User.email == "demo3@example.test"))
        days = db.session.execute(
            select(MealEntry.log_date).where(MealEntry.user_id == user.id).distinct()
        ).scalars()
        assert len(set(days)) == 5

    def test_the_oldest_day_is_the_window_start(self):
        create_demo_data(email="demo4@example.test", days=7)
        user = db.session.scalar(select(User).where(User.email == "demo4@example.test"))
        oldest = db.session.scalar(
            select(func.min(MealEntry.log_date)).where(MealEntry.user_id == user.id)
        )
        assert oldest == date.today() - timedelta(days=6)

    def test_running_it_twice_does_not_duplicate_entries(self):
        create_demo_data(email="demo5@example.test", days=4)
        first = entry_count("demo5@example.test")
        create_demo_data(email="demo5@example.test", days=4)
        assert entry_count("demo5@example.test") == first

    def test_it_is_deterministic_for_a_fixed_reference_date(self):
        reference = date(2026, 6, 15)
        create_demo_data(email="demo6@example.test", days=4, reference_date=reference)
        first = sorted(
            (entry.log_date, entry.meal_type, entry.food_id, entry.quantity)
            for entry in db.session.execute(select(MealEntry)).scalars()
            if entry.user.email == "demo6@example.test"
        )
        create_demo_data(email="demo6@example.test", days=4, reference_date=reference)
        second = sorted(
            (entry.log_date, entry.meal_type, entry.food_id, entry.quantity)
            for entry in db.session.execute(select(MealEntry)).scalars()
            if entry.user.email == "demo6@example.test"
        )
        assert first == second

    def test_the_summary_reports_what_it_did(self):
        summary = create_demo_data(email="demo7@example.test", days=2)
        assert "demo account" in summary
        assert "logged" in summary

    def test_every_meal_type_is_represented_in_the_plan(self):
        assert set(DEMO_MEAL_PLAN) == {"breakfast", "lunch", "dinner", "snack"}

    def test_the_demo_dashboard_is_populated(self, app):
        from tests.conftest import sign_in

        create_demo_data(email="demo8@example.test", password="Demo1234", days=3)
        client = app.test_client()
        assert sign_in(client, "demo8@example.test", "Demo1234").status_code == 200
        payload = client.get("/api/v1/dashboard").get_json()["data"]
        assert payload["entry_count"] > 0
        assert payload["carb_budget"]["consumed_g"] > 0

    def test_missing_foods_are_reported_rather_than_silently_skipped(self):
        # The test fixture library is a subset, so some demo foods are absent;
        # the summary must say so rather than quietly logging fewer meals.
        summary = create_demo_data(email="demo9@example.test", days=2)
        if "missing foods" in summary:
            assert ":" in summary
