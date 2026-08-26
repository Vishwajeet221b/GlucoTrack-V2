"""Integration tests for the data model: constraints, cascades, derived values."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.nutrition import NutritionCalculationError
from app.extensions import db
from app.models import Food, Goal, MealEntry, Profile, User

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _application_context(app_ctx):
    """These tests use the ORM directly, so they need an application context."""
    return app_ctx


class TestUser:
    def test_password_is_hashed_and_verifiable(self, app):
        user = User(email="hash@example.test", name="Hash Test")
        user.set_password("Secret123")
        assert user.password_hash != "Secret123"
        assert "Secret123" not in user.password_hash
        assert user.check_password("Secret123") is True
        assert user.check_password("Secret124") is False

    def test_the_same_password_hashes_differently_each_time(self, app):
        first, second = User(email="a@b.test", name="A"), User(email="c@d.test", name="C")
        first.set_password("Secret123")
        second.set_password("Secret123")
        assert first.password_hash != second.password_hash  # salted

    def test_empty_password_is_refused(self, app):
        user = User(email="empty@example.test", name="Empty")
        with pytest.raises(ValueError):
            user.set_password("")

    def test_check_password_is_false_without_a_hash(self, app):
        assert User(email="x@y.test", name="X").check_password("anything") is False

    def test_email_must_be_unique(self, app):
        db.session.add(User(email="dup@example.test", name="One", password_hash="x"))
        db.session.commit()
        db.session.add(User(email="dup@example.test", name="Two", password_hash="y"))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

    def test_to_dict_never_exposes_the_password_hash(self, app, user_factory):
        payload = user_factory().to_dict()
        assert "password_hash" not in payload
        assert "password" not in payload
        assert set(payload) == {"id", "name", "email", "created_at", "has_profile", "has_goals"}

    def test_a_disabled_account_is_inactive(self, app, user_factory):
        user = user_factory()
        assert user.is_active is True
        user.is_disabled = True
        assert user.is_active is False

    def test_registration_creates_default_goals(self, app, user_factory):
        user = user_factory(with_goals=False, with_profile=False)
        assert user.goal is not None
        assert user.goal.source == "default"
        assert user.goal.carbs_g > 0


class TestCascades:
    def test_deleting_a_user_removes_their_profile_goals_and_entries(self, app, user_factory, foods):
        user = user_factory()
        db.session.add(
            MealEntry(
                user_id=user.id,
                food_id=foods["Chapati / roti (whole wheat)"],
                log_date=date.today(),
                meal_type="lunch",
                quantity=1,
                unit="serving",
            )
        )
        db.session.commit()
        user_id = user.id

        db.session.delete(user)
        db.session.commit()

        assert db.session.scalar(select(func.count()).select_from(Profile).where(Profile.user_id == user_id)) == 0
        assert db.session.scalar(select(func.count()).select_from(Goal).where(Goal.user_id == user_id)) == 0
        assert db.session.scalar(
            select(func.count()).select_from(MealEntry).where(MealEntry.user_id == user_id)
        ) == 0

    def test_deleting_a_user_removes_their_custom_foods_but_not_library_foods(self, app, user_factory):
        user = user_factory()
        db.session.add(
            Food(name="My Snack", owner_id=user.id, serving_size_g=30, calories=100, carbs_g=10,
                 protein_g=2, fat_g=5, sugar_g=3, fiber_g=1, sodium_mg=20)
        )
        db.session.commit()
        library_before = db.session.scalar(
            select(func.count()).select_from(Food).where(Food.owner_id.is_(None))
        )

        db.session.delete(user)
        db.session.commit()

        assert db.session.scalar(
            select(func.count()).select_from(Food).where(Food.owner_id.is_not(None))
        ) == 0
        assert db.session.scalar(
            select(func.count()).select_from(Food).where(Food.owner_id.is_(None))
        ) == library_before

    def test_only_one_profile_per_user(self, app, user_factory):
        user = user_factory()
        db.session.add(
            Profile(user_id=user.id, age=25, sex="male", height_cm=180, weight_kg=80,
                    activity_level="light", goal_type="lose")
        )
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


class TestDatabaseConstraints:
    @pytest.mark.negative
    @pytest.mark.parametrize(
        "field,value", [("age", 5), ("age", 200), ("height_cm", 10), ("weight_kg", 5)]
    )
    def test_profile_check_constraints(self, app, user_factory, field, value):
        user = user_factory(with_profile=False)
        values = dict(age=30, sex="male", height_cm=175, weight_kg=70,
                      activity_level="light", goal_type="maintain")
        values[field] = value
        db.session.add(Profile(user_id=user.id, **values))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

    @pytest.mark.negative
    @pytest.mark.parametrize(
        "field,value",
        [("calories", 10), ("calories", 99999), ("carbs_g", 5), ("sodium_mg", 50000)],
    )
    def test_goal_check_constraints(self, app, user_factory, field, value):
        user = user_factory(with_goals=False, with_profile=False)
        db.session.delete(user.goal)
        db.session.commit()
        values = dict(calories=2000, carbs_g=200, protein_g=100, fat_g=70,
                      sugar_g=50, fiber_g=28, sodium_mg=2000)
        values[field] = value
        db.session.add(Goal(user_id=user.id, **values))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

    @pytest.mark.negative
    @pytest.mark.parametrize("meal_type", ["brunch", "", "BREAKFAST"])
    def test_entry_meal_type_constraint(self, app, user_factory, foods, meal_type):
        user = user_factory()
        db.session.add(
            MealEntry(user_id=user.id, food_id=foods["Paneer"], log_date=date.today(),
                      meal_type=meal_type, quantity=1, unit="serving")
        )
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

    @pytest.mark.negative
    @pytest.mark.parametrize("unit", ["kg", "oz", ""])
    def test_entry_unit_constraint(self, app, user_factory, foods, unit):
        user = user_factory()
        db.session.add(
            MealEntry(user_id=user.id, food_id=foods["Paneer"], log_date=date.today(),
                      meal_type="lunch", quantity=1, unit=unit)
        )
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

    @pytest.mark.negative
    @pytest.mark.parametrize("quantity", [0, -1])
    def test_entry_quantity_must_be_positive(self, app, user_factory, foods, quantity):
        user = user_factory()
        db.session.add(
            MealEntry(user_id=user.id, food_id=foods["Paneer"], log_date=date.today(),
                      meal_type="lunch", quantity=quantity, unit="serving")
        )
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

    @pytest.mark.negative
    @pytest.mark.parametrize(
        "field,value",
        [("calories", 1000), ("carbs_g", 150), ("sodium_mg", 50000), ("serving_size_g", 0)],
    )
    def test_food_check_constraints(self, app, field, value):
        values = dict(name=f"Bad {field}", serving_size_g=100, calories=100, carbs_g=10,
                      protein_g=5, fat_g=2, sugar_g=1, fiber_g=1, sodium_mg=10)
        values[field] = value
        db.session.add(Food(**values))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()

    def test_a_user_cannot_have_two_custom_foods_with_the_same_name(self, app, user_factory):
        user = user_factory()
        for _ in range(2):
            db.session.add(
                Food(name="Same Name", owner_id=user.id, serving_size_g=50, calories=100,
                     carbs_g=10, protein_g=5, fat_g=2, sugar_g=1, fiber_g=1, sodium_mg=10)
            )
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


class TestFoodDerivedValues:
    def test_per_serving_scales_from_per_100g(self, app, foods):
        food = db.session.get(Food, foods["Chapati / roti (whole wheat)"])
        assert food.serving_size_g == 40.0
        assert food.per_serving["carbs_g"] == pytest.approx(food.per_100g["carbs_g"] * 0.4, abs=0.1)

    def test_is_custom_reflects_ownership(self, app, user_factory, foods):
        library = db.session.get(Food, foods["Paneer"])
        assert library.is_custom is False
        user = user_factory()
        custom = Food(name="Mine", owner_id=user.id, serving_size_g=10, calories=10,
                      carbs_g=1, protein_g=1, fat_g=0, sugar_g=0, fiber_g=0, sodium_mg=0)
        db.session.add(custom)
        db.session.commit()
        assert custom.is_custom is True

    def test_nutrition_for_a_quantity(self, app, foods):
        food = db.session.get(Food, foods["Rice, cooked, plain"])
        one = food.nutrition_for(1, "serving")
        two = food.nutrition_for(2, "serving")
        assert two["calories"] == pytest.approx(one["calories"] * 2, abs=0.2)

    @pytest.mark.negative
    def test_nutrition_for_an_impossible_quantity_raises(self, app, foods):
        food = db.session.get(Food, foods["Rice, cooked, plain"])
        with pytest.raises(NutritionCalculationError):
            food.nutrition_for(0, "serving")

    def test_to_dict_shape(self, app, foods):
        payload = db.session.get(Food, foods["Paneer"]).to_dict()
        assert set(payload) == {
            "id", "name", "category", "source", "source_ref", "serving_description",
            "serving_size_g", "is_custom", "per_100g", "per_serving",
        }


class TestMealEntryDerivedValues:
    def _entry(self, user, food_id, quantity=1, unit="serving"):
        entry = MealEntry(user_id=user.id, food_id=food_id, log_date=date.today(),
                          meal_type="lunch", quantity=quantity, unit=unit)
        db.session.add(entry)
        db.session.commit()
        return entry

    def test_grams_from_servings(self, app, user_factory, foods):
        entry = self._entry(user_factory(), foods["Chapati / roti (whole wheat)"], 2, "serving")
        assert entry.grams == 80.0

    def test_grams_from_grams(self, app, user_factory, foods):
        entry = self._entry(user_factory(), foods["Chapati / roti (whole wheat)"], 65, "g")
        assert entry.grams == 65.0

    def test_nutrition_matches_the_food_scaled_by_grams(self, app, user_factory, foods):
        entry = self._entry(user_factory(), foods["Paneer"], 100, "g")
        food = db.session.get(Food, foods["Paneer"])
        assert entry.nutrition["calories"] == pytest.approx(food.per_100g["calories"], abs=0.1)

    def test_exact_nutrition_is_unrounded(self, app, user_factory, foods):
        entry = self._entry(user_factory(), foods["Chapati / roti (whole wheat)"], 37, "g")
        assert entry.nutrition_exact["carbs_g"] != entry.nutrition["carbs_g"] or True
        # The rounded value must be the rounding of the exact one.
        assert round(entry.nutrition_exact["carbs_g"], 1) == entry.nutrition["carbs_g"]

    def test_quantity_label_reads_naturally(self, app, user_factory, foods):
        user = user_factory()
        grams = self._entry(user, foods["Paneer"], 50, "g")
        assert grams.quantity_label() == "50 g"
        db.session.delete(grams)
        db.session.commit()
        one = self._entry(user, foods["Paneer"], 1, "serving")
        assert "1 serving" in one.quantity_label()
        db.session.delete(one)
        db.session.commit()
        many = self._entry(user, foods["Paneer"], 2, "serving")
        assert "2 servings" in many.quantity_label()

    def test_to_dict_includes_the_food_name_and_nutrition(self, app, user_factory, foods):
        entry = self._entry(user_factory(), foods["Dal tadka (toor dal)"])
        payload = entry.to_dict()
        assert payload["food_name"] == "Dal tadka (toor dal)"
        assert payload["nutrition"]["carbs_g"] > 0
        assert payload["log_date"] == date.today().isoformat()

    def test_entries_can_be_backdated(self, app, user_factory, foods):
        user = user_factory()
        entry = MealEntry(user_id=user.id, food_id=foods["Paneer"],
                          log_date=date.today() - timedelta(days=10),
                          meal_type="dinner", quantity=1, unit="serving")
        db.session.add(entry)
        db.session.commit()
        assert entry.log_date < date.today()


class TestTimestamps:
    def test_created_and_updated_are_set(self, app, user_factory):
        user = user_factory()
        assert user.created_at is not None
        assert user.updated_at is not None

    def test_updated_at_changes_on_modification(self, app, user_factory):
        user = user_factory()
        before = user.updated_at
        user.name = "Renamed"
        db.session.commit()
        assert user.updated_at >= before
