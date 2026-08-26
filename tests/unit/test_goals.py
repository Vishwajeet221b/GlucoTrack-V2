"""Unit tests for BMR / TDEE and the recommended daily goals."""

from __future__ import annotations

import pytest

from app.core.goals import (
    ACTIVITY_FACTORS,
    CARB_ENERGY_SHARE,
    FAT_ENERGY_SHARE,
    GOAL_ADJUSTMENTS,
    MAX_RECOMMENDED_CALORIES,
    MIN_RECOMMENDED_CALORIES,
    PROTEIN_ENERGY_SHARE,
    SODIUM_MG_TARGET,
    GoalCalculationError,
    basal_metabolic_rate,
    body_mass_index,
    goals_from_calories,
    recommend_goals,
    target_calories,
    total_daily_energy_expenditure,
)

pytestmark = pytest.mark.unit

PROFILE = {
    "sex": "male",
    "age": 30,
    "height_cm": 180.0,
    "weight_kg": 75.0,
    "activity_level": "moderate",
    "goal_type": "maintain",
}


class TestBasalMetabolicRate:
    def test_male_matches_the_published_equation(self):
        # 10*75 + 6.25*180 - 5*30 + 5 = 750 + 1125 - 150 + 5 = 1730
        assert basal_metabolic_rate("male", 75, 180, 30) == pytest.approx(1730.0)

    def test_female_matches_the_published_equation(self):
        # 10*62 + 6.25*165 - 5*30 - 161 = 620 + 1031.25 - 150 - 161 = 1340.25
        assert basal_metabolic_rate("female", 62, 165, 30) == pytest.approx(1340.25)

    def test_other_sits_midway_between_male_and_female(self):
        male = basal_metabolic_rate("male", 70, 170, 35)
        female = basal_metabolic_rate("female", 70, 170, 35)
        other = basal_metabolic_rate("other", 70, 170, 35)
        assert other == pytest.approx((male + female) / 2)

    def test_bmr_rises_with_weight(self):
        assert basal_metabolic_rate("male", 80, 180, 30) > basal_metabolic_rate("male", 70, 180, 30)

    def test_bmr_falls_with_age(self):
        assert basal_metabolic_rate("male", 75, 180, 50) < basal_metabolic_rate("male", 75, 180, 30)

    @pytest.mark.negative
    @pytest.mark.parametrize("sex", ["", "m", "MALE", None, "nonbinary"])
    def test_unknown_sex_is_rejected(self, sex):
        with pytest.raises(GoalCalculationError):
            basal_metabolic_rate(sex, 75, 180, 30)

    @pytest.mark.negative
    @pytest.mark.parametrize(
        "weight,height,age", [(0, 180, 30), (75, 0, 30), (75, 180, 0), (-5, 180, 30), ("x", 180, 30)]
    )
    def test_non_positive_or_non_numeric_measurements_are_rejected(self, weight, height, age):
        with pytest.raises(GoalCalculationError):
            basal_metabolic_rate("male", weight, height, age)


class TestTotalDailyEnergyExpenditure:
    @pytest.mark.equivalence
    @pytest.mark.parametrize("level,factor", sorted(ACTIVITY_FACTORS.items()))
    def test_each_activity_level_applies_its_factor(self, level, factor):
        assert total_daily_energy_expenditure(1700.0, level) == pytest.approx(1700.0 * factor)

    def test_more_activity_always_means_more_energy(self):
        order = ["sedentary", "light", "moderate", "active", "very_active"]
        values = [total_daily_energy_expenditure(1700.0, level) for level in order]
        assert values == sorted(values)

    @pytest.mark.negative
    def test_unknown_activity_level_is_rejected(self):
        with pytest.raises(GoalCalculationError):
            total_daily_energy_expenditure(1700.0, "athletic")


class TestTargetCalories:
    def test_maintain_keeps_the_expenditure(self):
        assert target_calories(2500.0, "maintain") == 2500

    def test_lose_reduces_by_fifteen_percent(self):
        # 2500 x 0.85 = 2125, rounded to the nearest 10 with halves going up
        assert target_calories(2500.0, "lose") == 2130

    def test_gain_adds_ten_percent(self):
        assert target_calories(2500.0, "gain") == 2750

    def test_result_is_rounded_to_the_nearest_ten(self):
        assert target_calories(2143.0, "maintain") % 10 == 0

    @pytest.mark.boundary
    def test_clamped_at_the_lower_limit(self):
        assert target_calories(500.0, "lose") == MIN_RECOMMENDED_CALORIES

    @pytest.mark.boundary
    def test_clamped_at_the_upper_limit(self):
        assert target_calories(9000.0, "gain") == MAX_RECOMMENDED_CALORIES

    @pytest.mark.negative
    def test_unknown_goal_type_is_rejected(self):
        with pytest.raises(GoalCalculationError):
            target_calories(2500.0, "bulk")

    @pytest.mark.equivalence
    @pytest.mark.parametrize("goal_type,sign", [("lose", -1), ("maintain", 0), ("gain", 1)])
    def test_direction_of_each_goal_type(self, goal_type, sign):
        result = target_calories(2500.0, goal_type)
        if sign < 0:
            assert result < 2500
        elif sign > 0:
            assert result > 2500
        else:
            assert result == 2500
        assert GOAL_ADJUSTMENTS[goal_type] * sign >= 0


class TestGoalsFromCalories:
    def test_macro_split_matches_the_documented_shares(self):
        goals = goals_from_calories(2000)
        assert goals["calories"] == 2000
        assert goals["carbs_g"] == round(2000 * CARB_ENERGY_SHARE / 4)
        assert goals["protein_g"] == round(2000 * PROTEIN_ENERGY_SHARE / 4)
        assert goals["fat_g"] == round(2000 * FAT_ENERGY_SHARE / 9)

    def test_macro_energy_reconstructs_the_calorie_target(self):
        goals = goals_from_calories(2400)
        energy = goals["carbs_g"] * 4 + goals["protein_g"] * 4 + goals["fat_g"] * 9
        assert energy == pytest.approx(2400, rel=0.02)

    def test_fibre_is_fourteen_grams_per_thousand_calories(self):
        assert goals_from_calories(2000)["fiber_g"] == 28
        assert goals_from_calories(1500)["fiber_g"] == 21

    def test_sugar_is_ten_percent_of_energy(self):
        assert goals_from_calories(2000)["sugar_g"] == 50

    def test_sodium_is_a_fixed_target(self):
        assert goals_from_calories(1200)["sodium_mg"] == SODIUM_MG_TARGET
        assert goals_from_calories(4000)["sodium_mg"] == SODIUM_MG_TARGET

    def test_all_goals_are_whole_numbers(self):
        for value in goals_from_calories(2137).values():
            assert isinstance(value, int)

    def test_goals_scale_with_calories(self):
        low = goals_from_calories(1500)
        high = goals_from_calories(3000)
        for key in ("carbs_g", "protein_g", "fat_g", "sugar_g", "fiber_g"):
            assert high[key] > low[key]

    @pytest.mark.negative
    @pytest.mark.parametrize("calories", [0, -100, None, "many"])
    def test_invalid_calorie_input_is_rejected(self, calories):
        with pytest.raises(GoalCalculationError):
            goals_from_calories(calories)


class TestRecommendGoals:
    def test_full_recommendation(self):
        result = recommend_goals(PROFILE)
        assert result["bmr"] == 1730
        assert result["tdee"] == round(1730 * ACTIVITY_FACTORS["moderate"])
        assert result["goals"]["calories"] == target_calories(1730 * ACTIVITY_FACTORS["moderate"], "maintain")
        assert "Mifflin" in result["explanation"]

    def test_recommendation_contains_all_seven_goals(self):
        goals = recommend_goals(PROFILE)["goals"]
        assert set(goals) == {
            "calories", "carbs_g", "protein_g", "fat_g", "sugar_g", "fiber_g", "sodium_mg"
        }

    def test_recommendation_is_deterministic(self):
        assert recommend_goals(PROFILE) == recommend_goals(PROFILE)

    def test_losing_weight_recommends_fewer_calories_than_maintaining(self):
        lose = recommend_goals(dict(PROFILE, goal_type="lose"))["goals"]["calories"]
        maintain = recommend_goals(PROFILE)["goals"]["calories"]
        assert lose < maintain

    @pytest.mark.negative
    @pytest.mark.parametrize(
        "missing", ["sex", "age", "height_cm", "weight_kg", "activity_level", "goal_type"]
    )
    def test_an_incomplete_profile_is_rejected_with_a_useful_message(self, missing):
        profile = dict(PROFILE)
        profile[missing] = None
        with pytest.raises(GoalCalculationError) as info:
            recommend_goals(profile)
        assert missing in str(info.value)

    @pytest.mark.negative
    def test_an_empty_profile_lists_every_missing_field(self):
        with pytest.raises(GoalCalculationError) as info:
            recommend_goals({})
        for field in ("sex", "age", "height_cm", "weight_kg", "activity_level", "goal_type"):
            assert field in str(info.value)


class TestBodyMassIndex:
    def test_known_value(self):
        # 75 kg at 1.80 m -> 23.1
        assert body_mass_index(75, 180)["bmi"] == 23.1

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "weight,height,category",
        [
            (45, 175, "Underweight"),     # 14.7
            (56.0, 175, "Underweight"),   # 18.29 -> displayed 18.3
            (56.6, 175, "Normal weight"), # 18.48 -> displayed 18.5, so not underweight
            (60, 175, "Normal weight"),   # 19.6
            (76.0, 175, "Normal weight"), # 24.82 -> displayed 24.8
            (76.5, 175, "Overweight"),    # 24.98 -> displayed 25.0, so overweight
            (77, 175, "Overweight"),      # 25.1
            (92, 175, "Obese"),         # 30.0
        ],
    )
    def test_who_categories(self, weight, height, category):
        assert body_mass_index(weight, height)["category"] == category

    @pytest.mark.negative
    def test_zero_height_is_rejected(self):
        with pytest.raises(GoalCalculationError):
            body_mass_index(70, 0)
