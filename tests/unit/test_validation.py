"""Unit tests for the validation layer.

Organised the way the technique is taught: equivalence classes first (one
representative per class), then boundary-value analysis on every numeric bound,
then the cross-field rules, then the error-reporting contract.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.core.validation import (
    AGE_MAX,
    AGE_MIN,
    EMAIL_MAX,
    FOOD_NUTRIENT_BOUNDS,
    GOAL_BOUNDS,
    HEIGHT_MAX,
    HEIGHT_MIN,
    MAX_BACKDATE_DAYS,
    NAME_MAX,
    NAME_MIN,
    PAGE_SIZE_DEFAULT,
    PAGE_SIZE_MAX,
    PASSWORD_MAX,
    PASSWORD_MIN,
    WEIGHT_MAX,
    WEIGHT_MIN,
    ValidationError,
    energy_consistency_warning,
    validate_custom_food,
    validate_entry,
    validate_entry_update,
    validate_goals,
    validate_login,
    validate_password_change,
    validate_profile,
    validate_registration,
    validate_search,
)

pytestmark = pytest.mark.unit

TODAY = date(2026, 8, 19)

VALID_REGISTRATION = {"name": "Asha Kumar", "email": "asha@example.com", "password": "Passw0rd1"}

VALID_PROFILE = {
    "age": 30,
    "sex": "female",
    "height_cm": 165,
    "weight_kg": 62,
    "activity_level": "moderate",
    "goal_type": "maintain",
    "dietary_preference": "vegetarian",
}

VALID_GOALS = {
    "calories": 2000,
    "carbs_g": 200,
    "protein_g": 100,
    "fat_g": 70,
    "sugar_g": 50,
    "fiber_g": 28,
    "sodium_mg": 2000,
}

VALID_FOOD = {
    "name": "Homemade granola",
    "category": "Grains & Cereals",
    "serving_description": "1/2 cup",
    "serving_size_g": 55,
    "calories": 450,
    "carbs_g": 60,
    "protein_g": 11,
    "fat_g": 18,
    "sugar_g": 18,
    "fiber_g": 8,
    "sodium_mg": 60,
}

VALID_ENTRY = {
    "food_id": 12,
    "meal_type": "lunch",
    "quantity": 2,
    "unit": "serving",
    "log_date": TODAY.isoformat(),
}


def fields_of(error: ValidationError):
    return {issue.field for issue in error.issues}


def codes_of(error: ValidationError):
    return {issue.code for issue in error.issues}


class TestRegistration:
    def test_valid_payload(self):
        result = validate_registration(VALID_REGISTRATION)
        assert result == {"name": "Asha Kumar", "email": "asha@example.com", "password": "Passw0rd1"}

    def test_email_is_lowercased_and_trimmed(self):
        result = validate_registration(dict(VALID_REGISTRATION, email="  ASHA@Example.COM  "))
        assert result["email"] == "asha@example.com"

    def test_name_is_trimmed(self):
        assert validate_registration(dict(VALID_REGISTRATION, name="  Asha  "))["name"] == "Asha"

    def test_password_whitespace_is_preserved(self):
        result = validate_registration(dict(VALID_REGISTRATION, password="  pass1word  "))
        assert result["password"] == "  pass1word  "

    def test_matching_confirmation_is_accepted(self):
        payload = dict(VALID_REGISTRATION, confirm_password="Passw0rd1")
        assert validate_registration(payload)["password"] == "Passw0rd1"

    @pytest.mark.negative
    def test_mismatched_confirmation_is_rejected(self):
        payload = dict(VALID_REGISTRATION, confirm_password="Different1")
        with pytest.raises(ValidationError) as info:
            validate_registration(payload)
        assert "confirm_password" in fields_of(info.value)

    @pytest.mark.equivalence
    @pytest.mark.parametrize(
        "email",
        [
            "plainaddress",          # no @
            "@example.com",          # no local part
            "user@",                 # no domain
            "user@example",          # no TLD
            "user@@example.com",     # two @
            "user name@example.com", # whitespace
            "user@exam ple.com",
            "",                      # empty
            "a@b.c",                 # TLD too short
        ],
    )
    def test_invalid_email_classes_are_rejected(self, email):
        with pytest.raises(ValidationError) as info:
            validate_registration(dict(VALID_REGISTRATION, email=email))
        assert "email" in fields_of(info.value)

    @pytest.mark.equivalence
    @pytest.mark.parametrize(
        "email",
        [
            "simple@example.com",
            "very.common@example.com",
            "with+symbol@example.co.uk",
            "with-dash@sub.domain.org",
            "under_score@example.io",
            "digits123@example.com",
        ],
    )
    def test_valid_email_classes_are_accepted(self, email):
        assert validate_registration(dict(VALID_REGISTRATION, email=email))["email"] == email.lower()

    @pytest.mark.equivalence
    @pytest.mark.parametrize(
        "password,code",
        [
            ("", "required"),
            ("short1", "too_short"),
            ("alllettersonly", "needs_digit"),
            ("12345678", "needs_letter"),
            ("x" * (PASSWORD_MAX + 1) + "1", "too_long"),
        ],
    )
    def test_password_rule_classes(self, password, code):
        with pytest.raises(ValidationError) as info:
            validate_registration(dict(VALID_REGISTRATION, password=password))
        assert code in codes_of(info.value)

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "length,valid",
        [(PASSWORD_MIN - 1, False), (PASSWORD_MIN, True), (PASSWORD_MAX, True), (PASSWORD_MAX + 1, False)],
    )
    def test_password_length_boundaries(self, length, valid):
        password = "a1" + "x" * (length - 2)
        assert len(password) == length
        payload = dict(VALID_REGISTRATION, password=password)
        if valid:
            assert validate_registration(payload)["password"] == password
        else:
            with pytest.raises(ValidationError):
                validate_registration(payload)

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "length,valid",
        [(NAME_MIN - 1, False), (NAME_MIN, True), (NAME_MAX, True), (NAME_MAX + 1, False)],
    )
    def test_name_length_boundaries(self, length, valid):
        payload = dict(VALID_REGISTRATION, name="n" * length)
        if valid:
            assert len(validate_registration(payload)["name"]) == length
        else:
            with pytest.raises(ValidationError):
                validate_registration(payload)

    @pytest.mark.boundary
    def test_email_length_boundary(self):
        local = "a" * (EMAIL_MAX - len("@example.com"))
        assert len(local + "@example.com") == EMAIL_MAX
        validate_registration(dict(VALID_REGISTRATION, email=local + "@example.com"))
        with pytest.raises(ValidationError):
            validate_registration(dict(VALID_REGISTRATION, email=local + "b@example.com"))

    @pytest.mark.negative
    def test_all_problems_are_reported_together(self):
        with pytest.raises(ValidationError) as info:
            validate_registration({"name": "", "email": "nope", "password": "x"})
        assert fields_of(info.value) == {"name", "email", "password"}


class TestLogin:
    def test_valid_payload(self):
        result = validate_login({"email": "user@example.com", "password": "anything"})
        assert result == {"email": "user@example.com", "password": "anything"}

    def test_login_does_not_apply_the_password_strength_rules(self):
        # An account created before a policy change must still be able to sign in.
        assert validate_login({"email": "user@example.com", "password": "old"})["password"] == "old"

    @pytest.mark.negative
    @pytest.mark.parametrize("payload", [{}, {"email": "user@example.com"}, {"password": "x"}])
    def test_missing_fields_are_rejected(self, payload):
        with pytest.raises(ValidationError):
            validate_login(payload)


class TestPasswordChange:
    def test_valid_payload(self):
        result = validate_password_change(
            {"current_password": "old", "new_password": "Newpass1", "confirm_password": "Newpass1"}
        )
        assert result["new_password"] == "Newpass1"

    @pytest.mark.negative
    def test_mismatched_confirmation_is_rejected(self):
        with pytest.raises(ValidationError) as info:
            validate_password_change(
                {"current_password": "old", "new_password": "Newpass1", "confirm_password": "Other1"}
            )
        assert "confirm_password" in fields_of(info.value)

    @pytest.mark.negative
    def test_the_new_password_must_meet_the_policy(self):
        with pytest.raises(ValidationError):
            validate_password_change(
                {"current_password": "old", "new_password": "weak", "confirm_password": "weak"}
            )


class TestProfile:
    def test_valid_payload(self):
        result = validate_profile(VALID_PROFILE)
        assert result["age"] == 30
        assert result["height_cm"] == 165.0
        assert result["dietary_preference"] == "vegetarian"

    def test_dietary_preference_defaults_when_absent(self):
        payload = dict(VALID_PROFILE)
        del payload["dietary_preference"]
        assert validate_profile(payload)["dietary_preference"] == "none"

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "field,value,valid",
        [
            ("age", AGE_MIN - 1, False),
            ("age", AGE_MIN, True),
            ("age", AGE_MAX, True),
            ("age", AGE_MAX + 1, False),
            ("height_cm", HEIGHT_MIN - 0.1, False),
            ("height_cm", HEIGHT_MIN, True),
            ("height_cm", HEIGHT_MAX, True),
            ("height_cm", HEIGHT_MAX + 0.1, False),
            ("weight_kg", WEIGHT_MIN - 0.1, False),
            ("weight_kg", WEIGHT_MIN, True),
            ("weight_kg", WEIGHT_MAX, True),
            ("weight_kg", WEIGHT_MAX + 0.1, False),
        ],
    )
    def test_numeric_boundaries(self, field, value, valid):
        payload = dict(VALID_PROFILE, **{field: value})
        if valid:
            assert validate_profile(payload)[field] == value
        else:
            with pytest.raises(ValidationError) as info:
                validate_profile(payload)
            assert field in fields_of(info.value)

    @pytest.mark.negative
    def test_fractional_age_is_rejected(self):
        with pytest.raises(ValidationError) as info:
            validate_profile(dict(VALID_PROFILE, age=30.5))
        assert "not_an_integer" in codes_of(info.value)

    @pytest.mark.equivalence
    @pytest.mark.parametrize(
        "field,value",
        [
            ("sex", "M"),
            ("sex", "unknown"),
            ("activity_level", "extreme"),
            ("goal_type", "recomp"),
            ("dietary_preference", "carnivore"),
        ],
    )
    def test_invalid_enumeration_values_are_rejected(self, field, value):
        with pytest.raises(ValidationError) as info:
            validate_profile(dict(VALID_PROFILE, **{field: value}))
        assert field in fields_of(info.value)

    @pytest.mark.negative
    @pytest.mark.parametrize("value", ["", None, "abc", "12kg"])
    def test_non_numeric_weight_is_rejected(self, value):
        with pytest.raises(ValidationError):
            validate_profile(dict(VALID_PROFILE, weight_kg=value))


class TestGoals:
    def test_valid_payload(self):
        assert validate_goals(VALID_GOALS) == VALID_GOALS

    @pytest.mark.boundary
    @pytest.mark.parametrize("field", sorted(GOAL_BOUNDS))
    def test_lower_bound_is_inclusive(self, field):
        low = GOAL_BOUNDS[field][0]
        payload = dict(VALID_GOALS, **{field: low})
        # Some minima break a cross-field rule; check only that the field itself
        # is not the one complaining.
        try:
            assert validate_goals(payload)[field] == low
        except ValidationError as error:
            assert field not in {issue.field for issue in error.issues if issue.code.startswith("too_")}

    @pytest.mark.boundary
    @pytest.mark.parametrize("field", sorted(GOAL_BOUNDS))
    def test_just_below_the_lower_bound_is_rejected(self, field):
        low = GOAL_BOUNDS[field][0]
        with pytest.raises(ValidationError) as info:
            validate_goals(dict(VALID_GOALS, **{field: low - 1}))
        assert field in fields_of(info.value)

    @pytest.mark.boundary
    @pytest.mark.parametrize("field", sorted(GOAL_BOUNDS))
    def test_just_above_the_upper_bound_is_rejected(self, field):
        high = GOAL_BOUNDS[field][1]
        with pytest.raises(ValidationError) as info:
            validate_goals(dict(VALID_GOALS, **{field: high + 1}))
        assert field in fields_of(info.value)

    @pytest.mark.negative
    def test_sugar_goal_above_carbohydrate_goal_is_rejected(self):
        with pytest.raises(ValidationError) as info:
            validate_goals(dict(VALID_GOALS, sugar_g=250))
        assert "sugar_exceeds_carbs" in codes_of(info.value)

    @pytest.mark.negative
    def test_fibre_goal_above_carbohydrate_goal_is_rejected(self):
        with pytest.raises(ValidationError) as info:
            validate_goals(dict(VALID_GOALS, carbs_g=25, fiber_g=60, calories=800, protein_g=40, fat_g=30))
        assert "fiber_exceeds_carbs" in codes_of(info.value)

    @pytest.mark.negative
    def test_macros_far_above_the_calorie_goal_are_rejected(self):
        with pytest.raises(ValidationError) as info:
            validate_goals(dict(VALID_GOALS, calories=800))
        assert "macros_exceed_calories" in codes_of(info.value)

    @pytest.mark.negative
    def test_macros_far_below_the_calorie_goal_are_rejected(self):
        payload = dict(VALID_GOALS, calories=6000, carbs_g=100, protein_g=50, fat_g=30, sugar_g=20)
        with pytest.raises(ValidationError) as info:
            validate_goals(payload)
        assert "macros_below_calories" in codes_of(info.value)

    def test_a_low_carbohydrate_plan_is_still_accepted(self):
        payload = {
            "calories": 1800, "carbs_g": 90, "protein_g": 135,
            "fat_g": 100, "sugar_g": 25, "fiber_g": 25, "sodium_mg": 2300,
        }
        assert validate_goals(payload)["carbs_g"] == 90

    def test_cross_field_rules_only_run_when_the_fields_are_sound(self):
        # One bad field should not also produce confusing cross-field errors.
        with pytest.raises(ValidationError) as info:
            validate_goals(dict(VALID_GOALS, carbs_g="abc"))
        assert codes_of(info.value) == {"not_a_number"}


class TestEntry:
    def test_valid_payload(self):
        result = validate_entry(VALID_ENTRY, today=TODAY)
        assert result["food_id"] == 12
        assert result["quantity"] == 2.0
        assert result["log_date"] == TODAY

    def test_unit_defaults_to_servings(self):
        payload = dict(VALID_ENTRY)
        del payload["unit"]
        assert validate_entry(payload, today=TODAY)["unit"] == "serving"

    def test_date_defaults_to_today(self):
        payload = dict(VALID_ENTRY)
        del payload["log_date"]
        assert validate_entry(payload, today=TODAY)["log_date"] == TODAY

    def test_note_is_optional(self):
        assert validate_entry(VALID_ENTRY, today=TODAY)["note"] is None
        assert validate_entry(dict(VALID_ENTRY, note="with ghee"), today=TODAY)["note"] == "with ghee"

    @pytest.mark.equivalence
    @pytest.mark.parametrize("meal", ["breakfast", "lunch", "dinner", "snack"])
    def test_every_valid_meal_type(self, meal):
        assert validate_entry(dict(VALID_ENTRY, meal_type=meal), today=TODAY)["meal_type"] == meal

    @pytest.mark.equivalence
    @pytest.mark.parametrize("meal", ["brunch", "Breakfast", "", "supper", None, "tea"])
    def test_invalid_meal_types_are_rejected(self, meal):
        with pytest.raises(ValidationError) as info:
            validate_entry(dict(VALID_ENTRY, meal_type=meal), today=TODAY)
        assert "meal_type" in fields_of(info.value)

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "quantity,unit,valid",
        [
            (0.09, "serving", False),
            (0.1, "serving", True),
            (50, "serving", True),
            (50.1, "serving", False),
            (0.09, "g", False),
            (0.1, "g", True),
            (5000, "g", True),
            (5000.1, "g", False),
        ],
    )
    def test_quantity_boundaries_depend_on_the_unit(self, quantity, unit, valid):
        payload = dict(VALID_ENTRY, quantity=quantity, unit=unit)
        if valid:
            assert validate_entry(payload, today=TODAY)["quantity"] == quantity
        else:
            with pytest.raises(ValidationError) as info:
                validate_entry(payload, today=TODAY)
            assert "quantity" in fields_of(info.value)

    @pytest.mark.negative
    def test_future_date_is_rejected(self):
        payload = dict(VALID_ENTRY, log_date=(TODAY + timedelta(days=1)).isoformat())
        with pytest.raises(ValidationError) as info:
            validate_entry(payload, today=TODAY)
        assert "in_future" in codes_of(info.value)

    @pytest.mark.boundary
    def test_backdating_boundary(self):
        oldest = TODAY - timedelta(days=MAX_BACKDATE_DAYS)
        assert validate_entry(dict(VALID_ENTRY, log_date=oldest.isoformat()), today=TODAY)["log_date"] == oldest
        with pytest.raises(ValidationError) as info:
            validate_entry(
                dict(VALID_ENTRY, log_date=(oldest - timedelta(days=1)).isoformat()), today=TODAY
            )
        assert "too_old" in codes_of(info.value)

    def test_a_blank_date_means_today(self):
        assert validate_entry(dict(VALID_ENTRY, log_date=""), today=TODAY)["log_date"] == TODAY

    @pytest.mark.negative
    @pytest.mark.parametrize(
        "value", ["19-08-2026", "2026/08/19", "not a date", "2026-13-01", "2026-02-30", "20260819"]
    )
    def test_malformed_dates_are_rejected(self, value):
        with pytest.raises(ValidationError) as info:
            validate_entry(dict(VALID_ENTRY, log_date=value), today=TODAY)
        assert "log_date" in fields_of(info.value)

    @pytest.mark.negative
    @pytest.mark.parametrize("food_id", [0, -1, "abc", None, 1.5])
    def test_invalid_food_reference_is_rejected(self, food_id):
        with pytest.raises(ValidationError) as info:
            validate_entry(dict(VALID_ENTRY, food_id=food_id), today=TODAY)
        assert "food_id" in fields_of(info.value)

    def test_update_payload_does_not_require_a_food_id(self):
        result = validate_entry_update(
            {"meal_type": "dinner", "quantity": 1.5, "unit": "g"}, today=TODAY
        )
        assert result["meal_type"] == "dinner"
        assert "food_id" not in result

    def test_an_absent_date_on_an_update_means_leave_it_alone(self):
        # Contrast with create, where an absent date means "today". Defaulting to
        # today on an update would silently move a backdated entry.
        result = validate_entry_update({"meal_type": "dinner", "quantity": 1}, today=TODAY)
        assert result["log_date"] is None

    def test_a_supplied_date_on_an_update_is_used(self):
        result = validate_entry_update(
            {"meal_type": "dinner", "quantity": 1, "log_date": "2026-08-18"}, today=TODAY
        )
        assert result["log_date"] == date(2026, 8, 18)


class TestCustomFood:
    def test_valid_payload(self):
        result = validate_custom_food(VALID_FOOD)
        assert result["name"] == "Homemade granola"
        assert result["serving_size_g"] == 55.0

    def test_optional_fields_get_defaults(self):
        payload = {key: value for key, value in VALID_FOOD.items()
                   if key not in ("category", "serving_description")}
        result = validate_custom_food(payload)
        assert result["category"] == "Other"
        assert result["serving_description"] == "1 serving"

    @pytest.mark.boundary
    @pytest.mark.parametrize("field", sorted(FOOD_NUTRIENT_BOUNDS))
    def test_nutrient_lower_bound_is_inclusive(self, field):
        # Start from a food with no sugar or fibre, so dropping carbohydrate to
        # its minimum cannot trip the "sugar/fibre are part of carbohydrate" rule.
        base = dict(VALID_FOOD, carbs_g=10, protein_g=5, fat_g=5, sugar_g=0, fiber_g=0, calories=105)
        low = FOOD_NUTRIENT_BOUNDS[field][0]
        result = validate_custom_food(dict(base, **{field: low}))
        assert result[field] == low

    @pytest.mark.boundary
    @pytest.mark.parametrize("field", sorted(FOOD_NUTRIENT_BOUNDS))
    def test_nutrient_below_the_lower_bound_is_rejected(self, field):
        low = FOOD_NUTRIENT_BOUNDS[field][0]
        with pytest.raises(ValidationError) as info:
            validate_custom_food(dict(VALID_FOOD, **{field: low - 1}))
        assert field in fields_of(info.value)

    @pytest.mark.boundary
    @pytest.mark.parametrize("field", sorted(FOOD_NUTRIENT_BOUNDS))
    def test_nutrient_above_the_upper_bound_is_rejected(self, field):
        high = FOOD_NUTRIENT_BOUNDS[field][1]
        with pytest.raises(ValidationError) as info:
            validate_custom_food(dict(VALID_FOOD, **{field: high + 1}))
        assert field in fields_of(info.value)

    @pytest.mark.boundary
    @pytest.mark.parametrize("size,valid", [(0.05, False), (0.1, True), (2000, True), (2000.1, False)])
    def test_serving_size_boundaries(self, size, valid):
        payload = dict(VALID_FOOD, serving_size_g=size)
        if valid:
            assert validate_custom_food(payload)["serving_size_g"] == size
        else:
            with pytest.raises(ValidationError):
                validate_custom_food(payload)

    @pytest.mark.negative
    def test_sugar_above_carbohydrate_is_rejected(self):
        with pytest.raises(ValidationError) as info:
            validate_custom_food(dict(VALID_FOOD, sugar_g=70, carbs_g=60))
        assert "sugar_exceeds_carbs" in codes_of(info.value)

    @pytest.mark.negative
    def test_fibre_above_carbohydrate_is_rejected(self):
        with pytest.raises(ValidationError) as info:
            validate_custom_food(dict(VALID_FOOD, fiber_g=70, carbs_g=60))
        assert "fiber_exceeds_carbs" in codes_of(info.value)

    @pytest.mark.negative
    def test_macros_totalling_more_than_one_hundred_grams_are_rejected(self):
        with pytest.raises(ValidationError) as info:
            validate_custom_food(dict(VALID_FOOD, carbs_g=50, protein_g=40, fat_g=40, sugar_g=10, fiber_g=5))
        assert "macros_exceed_100g" in codes_of(info.value)

    @pytest.mark.boundary
    def test_macros_totalling_exactly_one_hundred_grams_are_accepted(self):
        payload = dict(VALID_FOOD, calories=500, carbs_g=50, protein_g=25, fat_g=25, sugar_g=10, fiber_g=5)
        assert validate_custom_food(payload)["carbs_g"] == 50.0

    @pytest.mark.negative
    def test_pure_fat_is_accepted_because_a_single_macro_can_reach_one_hundred(self):
        payload = dict(VALID_FOOD, calories=884, carbs_g=0, protein_g=0, fat_g=100, sugar_g=0, fiber_g=0)
        assert validate_custom_food(payload)["fat_g"] == 100.0

    @pytest.mark.negative
    @pytest.mark.parametrize("name", ["", "x", "  ", "y" * (NAME_MAX + 1)])
    def test_bad_names_are_rejected(self, name):
        with pytest.raises(ValidationError) as info:
            validate_custom_food(dict(VALID_FOOD, name=name))
        assert "name" in fields_of(info.value)

    @pytest.mark.negative
    def test_unknown_category_is_rejected(self):
        with pytest.raises(ValidationError) as info:
            validate_custom_food(dict(VALID_FOOD, category="Space Food"))
        assert "category" in fields_of(info.value)


class TestEnergyConsistencyWarning:
    def test_consistent_food_produces_no_warning(self):
        assert energy_consistency_warning(VALID_FOOD) is None

    def test_inconsistent_food_produces_a_warning(self):
        warning = energy_consistency_warning(dict(VALID_FOOD, calories=100))
        assert warning is not None
        assert "kcal" in warning

    def test_low_energy_foods_are_not_warned_about(self):
        assert energy_consistency_warning({"calories": 5, "carbs_g": 1}) is None

    def test_the_warning_never_raises_on_garbage(self):
        assert energy_consistency_warning({"calories": "x"}) is None


class TestSearchParameters:
    def test_defaults(self):
        result = validate_search({})
        assert result == {"q": "", "category": "", "page": 1, "per_page": PAGE_SIZE_DEFAULT, "scope": "all"}

    def test_query_is_trimmed_and_truncated(self):
        result = validate_search({"q": "  " + "a" * 200 + "  "})
        assert len(result["q"]) == 60

    def test_unknown_category_is_ignored_rather_than_rejected(self):
        assert validate_search({"category": "Nonsense"})["category"] == ""

    def test_valid_category_passes_through(self):
        assert validate_search({"category": "Fruits"})["category"] == "Fruits"

    @pytest.mark.boundary
    @pytest.mark.parametrize("per_page,expected", [(1, 1), (PAGE_SIZE_MAX, PAGE_SIZE_MAX)])
    def test_page_size_within_bounds(self, per_page, expected):
        assert validate_search({"per_page": per_page})["per_page"] == expected

    @pytest.mark.boundary
    @pytest.mark.parametrize("per_page", [0, -1, PAGE_SIZE_MAX + 1, 1000])
    def test_page_size_outside_bounds_is_rejected(self, per_page):
        with pytest.raises(ValidationError):
            validate_search({"per_page": per_page})

    @pytest.mark.negative
    @pytest.mark.parametrize("page", [0, -5, "abc"])
    def test_invalid_page_numbers_are_rejected(self, page):
        with pytest.raises(ValidationError):
            validate_search({"page": page})

    @pytest.mark.equivalence
    @pytest.mark.parametrize("scope", ["all", "custom", "library"])
    def test_valid_scopes(self, scope):
        assert validate_search({"scope": scope})["scope"] == scope

    @pytest.mark.negative
    def test_invalid_scope_is_rejected(self):
        with pytest.raises(ValidationError):
            validate_search({"scope": "everyone"})

    def test_hostile_query_strings_are_carried_through_untouched(self):
        # Validation does not sanitise; escaping happens at the SQL and template
        # layers. This asserts the value is preserved rather than silently
        # mangled, which is what the security tests then rely on.
        hostile = "'; DROP TABLE foods;--"
        assert validate_search({"q": hostile})["q"] == hostile


class TestErrorContract:
    def test_error_exposes_fields_as_dictionaries(self):
        with pytest.raises(ValidationError) as info:
            validate_goals(dict(VALID_GOALS, calories=1))
        payload = info.value.fields
        assert isinstance(payload, list)
        assert set(payload[0]) == {"field", "code", "message"}

    def test_by_field_returns_one_message_per_field(self):
        with pytest.raises(ValidationError) as info:
            validate_registration({"name": "", "email": "", "password": ""})
        mapping = info.value.by_field()
        assert set(mapping) == {"name", "email", "password"}
        assert all(isinstance(message, str) and message for message in mapping.values())

    def test_first_message_is_human_readable(self):
        with pytest.raises(ValidationError) as info:
            validate_profile(dict(VALID_PROFILE, age=5))
        message = info.value.first_message()
        assert "13" in message
        assert message.endswith(".")

    def test_messages_state_the_bound_that_was_broken(self):
        with pytest.raises(ValidationError) as info:
            validate_goals(dict(VALID_GOALS, calories=99999))
        assert "6000" in info.value.first_message()
