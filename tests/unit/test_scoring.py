"""Unit tests for the Meal Balance Score.

The score is deterministic and rule-based, so it can be verified by hand.  These
tests check the ramp helpers in isolation, then each of the five components, then
the composed score, its grade bands, and its documented invariants (0-100,
portion independence, monotonicity, determinism).
"""

from __future__ import annotations

import pytest

from app.core.nutrition import zero_totals
from app.core.scoring import (
    CARB_SHARE_IDEAL_HIGH,
    CARB_SHARE_IDEAL_LOW,
    CARB_SHARE_ZERO_HIGH,
    CARB_SHARE_ZERO_LOW,
    COMPONENT_COUNT,
    COMPONENT_MAX_POINTS,
    FIBER_PER_100KCAL_FULL,
    MIN_SCORABLE_CALORIES,
    PROTEIN_PER_100KCAL_FULL,
    SODIUM_PER_100KCAL_FULL,
    SODIUM_PER_100KCAL_ZERO,
    SUGAR_PER_100KCAL_FULL,
    SUGAR_PER_100KCAL_ZERO,
    ScoringError,
    grade_for,
    meal_balance_score,
    per_100_kcal,
    plateau,
    ramp_down,
    ramp_up,
    score_or_none,
)

pytestmark = pytest.mark.unit


def totals(**overrides):
    base = zero_totals()
    base.update(overrides)
    return base


def component(result, key):
    return next(item for item in result["components"] if item["key"] == key)


# A deliberately well-balanced 500 kcal meal, built so every component lands on
# or inside its full-marks reference value:
#   protein 25 g   -> 5.0 g per 100 kcal   (full marks at >= 5.0)
#   fibre   7.5 g  -> 1.5 g per 100 kcal   (full marks at >= 1.5)
#   carbs   62.5 g -> 250 of 500 macro kcal = 50% share (ideal band 40-55%)
#   sugar   8 g    -> 1.6 g per 100 kcal   (full marks at <= 2.0)
#   sodium  400 mg -> 80 mg per 100 kcal   (full marks at <= 100)
BALANCED_MEAL = totals(
    calories=500.0,
    carbs_g=62.5,
    protein_g=25.0,
    fat_g=16.67,
    sugar_g=8.0,
    fiber_g=7.5,
    sodium_mg=400.0,
)


class TestRampHelpers:
    @pytest.mark.parametrize(
        "value,expected",
        [(0, 0.0), (2.5, 0.5), (5, 1.0), (7, 1.0), (-1, 0.0)],
    )
    def test_ramp_up(self, value, expected):
        assert ramp_up(value, 0, 5) == pytest.approx(expected)

    @pytest.mark.parametrize(
        "value,expected",
        [(0, 1.0), (2, 1.0), (6, 0.5), (10, 0.0), (99, 0.0)],
    )
    def test_ramp_down(self, value, expected):
        assert ramp_down(value, 2, 10) == pytest.approx(expected)

    @pytest.mark.parametrize(
        "value,expected",
        [(15, 0.0), (27.5, 0.5), (40, 1.0), (47, 1.0), (55, 1.0), (65, 0.5), (75, 0.0), (90, 0.0)],
    )
    def test_plateau(self, value, expected):
        assert plateau(value, 15, 40, 55, 75) == pytest.approx(expected)

    @pytest.mark.negative
    def test_ramp_up_rejects_an_inverted_range(self):
        with pytest.raises(ScoringError):
            ramp_up(1, 10, 5)

    @pytest.mark.negative
    def test_ramp_down_rejects_an_inverted_range(self):
        with pytest.raises(ScoringError):
            ramp_down(1, 10, 5)

    @pytest.mark.negative
    def test_plateau_rejects_bad_bounds(self):
        with pytest.raises(ScoringError):
            plateau(1, 40, 15, 55, 75)

    def test_per_100_kcal(self):
        assert per_100_kcal(25, 500) == pytest.approx(5.0)
        assert per_100_kcal(1, 100) == pytest.approx(1.0)

    @pytest.mark.negative
    def test_per_100_kcal_rejects_zero_energy(self):
        with pytest.raises(ScoringError):
            per_100_kcal(10, 0)


class TestComponentScores:
    def test_protein_at_the_reference_value_scores_full_marks(self):
        result = meal_balance_score(BALANCED_MEAL)
        assert component(result, "protein")["points"] == COMPONENT_MAX_POINTS

    def test_protein_at_half_the_reference_scores_half_marks(self):
        meal = totals(calories=500.0, carbs_g=62.5, protein_g=12.5, fat_g=16.67, fiber_g=7.5)
        assert component(meal_balance_score(meal), "protein")["points"] == pytest.approx(10.0)

    def test_no_protein_scores_zero(self):
        meal = totals(calories=400.0, carbs_g=100.0)
        assert component(meal_balance_score(meal), "protein")["points"] == 0.0

    def test_fibre_at_the_reference_value_scores_full_marks(self):
        assert component(meal_balance_score(BALANCED_MEAL), "fiber")["points"] == COMPONENT_MAX_POINTS

    def test_fibre_above_the_reference_does_not_score_more_than_full(self):
        meal = totals(calories=500.0, carbs_g=62.5, protein_g=25.0, fat_g=16.67, fiber_g=40.0)
        assert component(meal_balance_score(meal), "fiber")["points"] == COMPONENT_MAX_POINTS

    def test_carbohydrate_share_inside_the_ideal_band_scores_full_marks(self):
        assert component(meal_balance_score(BALANCED_MEAL), "carb_share")["points"] == COMPONENT_MAX_POINTS

    def test_a_very_high_carbohydrate_share_loses_marks(self):
        # Nothing but sugar: 100% of energy from carbohydrate, past the zero point.
        meal = totals(calories=400.0, carbs_g=100.0, sugar_g=100.0)
        assert component(meal_balance_score(meal), "carb_share")["points"] == 0.0

    def test_a_very_low_carbohydrate_share_also_loses_marks(self):
        meal = totals(calories=900.0, fat_g=100.0)
        assert component(meal_balance_score(meal), "carb_share")["points"] == 0.0

    def test_low_sugar_scores_full_marks(self):
        meal = totals(calories=500.0, carbs_g=62.5, protein_g=25.0, fat_g=16.67, fiber_g=7.5, sugar_g=5.0)
        assert component(meal_balance_score(meal), "sugar")["points"] == COMPONENT_MAX_POINTS

    def test_very_sugary_meal_scores_zero_on_sugar(self):
        meal = totals(calories=400.0, carbs_g=100.0, sugar_g=95.0)
        assert component(meal_balance_score(meal), "sugar")["points"] == 0.0

    def test_low_sodium_scores_full_marks(self):
        assert component(meal_balance_score(BALANCED_MEAL), "sodium")["points"] == COMPONENT_MAX_POINTS

    def test_very_salty_meal_scores_zero_on_sodium(self):
        meal = totals(calories=200.0, carbs_g=25.0, protein_g=10.0, fat_g=5.0, sodium_mg=2000.0)
        assert component(meal_balance_score(meal), "sodium")["points"] == 0.0

    def test_every_component_is_reported_with_its_measurement(self):
        result = meal_balance_score(BALANCED_MEAL)
        assert len(result["components"]) == COMPONENT_COUNT
        for item in result["components"]:
            assert set(item) >= {"key", "label", "points", "max_points", "value", "unit", "target"}
            assert 0 <= item["points"] <= COMPONENT_MAX_POINTS


class TestComponentBoundaries:
    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "protein_per_100kcal,expected_points",
        [(0.0, 0.0), (1.25, 5.0), (2.5, 10.0), (4.99, 20.0), (PROTEIN_PER_100KCAL_FULL, 20.0), (9.0, 20.0)],
    )
    def test_protein_ramp_boundaries(self, protein_per_100kcal, expected_points):
        calories = 500.0
        protein = protein_per_100kcal * calories / 100.0
        meal = totals(calories=calories, carbs_g=50.0, protein_g=protein, fat_g=10.0)
        points = component(meal_balance_score(meal), "protein")["points"]
        assert points == pytest.approx(expected_points, abs=0.15)

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "fibre_per_100kcal,expected_points",
        [(0.0, 0.0), (0.75, 10.0), (FIBER_PER_100KCAL_FULL, 20.0), (3.0, 20.0)],
    )
    def test_fibre_ramp_boundaries(self, fibre_per_100kcal, expected_points):
        calories = 400.0
        meal = totals(
            calories=calories,
            carbs_g=50.0,
            protein_g=10.0,
            fat_g=10.0,
            fiber_g=fibre_per_100kcal * calories / 100.0,
        )
        assert component(meal_balance_score(meal), "fiber")["points"] == pytest.approx(
            expected_points, abs=0.15
        )

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "sugar_per_100kcal,expected_points",
        [
            (0.0, 20.0),
            (SUGAR_PER_100KCAL_FULL, 20.0),
            (6.0, 10.0),
            (SUGAR_PER_100KCAL_ZERO, 0.0),
            (20.0, 0.0),
        ],
    )
    def test_sugar_ramp_boundaries(self, sugar_per_100kcal, expected_points):
        calories = 400.0
        sugar = sugar_per_100kcal * calories / 100.0
        meal = totals(calories=calories, carbs_g=max(sugar, 50.0), protein_g=10.0, fat_g=5.0, sugar_g=sugar)
        assert component(meal_balance_score(meal), "sugar")["points"] == pytest.approx(
            expected_points, abs=0.15
        )

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "sodium_per_100kcal,expected_points",
        [
            (0.0, 20.0),
            (SODIUM_PER_100KCAL_FULL, 20.0),
            (300.0, 10.0),
            (SODIUM_PER_100KCAL_ZERO, 0.0),
            (900.0, 0.0),
        ],
    )
    def test_sodium_ramp_boundaries(self, sodium_per_100kcal, expected_points):
        calories = 400.0
        meal = totals(
            calories=calories,
            carbs_g=50.0,
            protein_g=10.0,
            fat_g=5.0,
            sodium_mg=sodium_per_100kcal * calories / 100.0,
        )
        assert component(meal_balance_score(meal), "sodium")["points"] == pytest.approx(
            expected_points, abs=0.15
        )

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "share,expected_points",
        [
            (CARB_SHARE_ZERO_LOW, 0.0),
            (CARB_SHARE_IDEAL_LOW, 20.0),
            (CARB_SHARE_IDEAL_HIGH, 20.0),
            (CARB_SHARE_ZERO_HIGH, 0.0),
        ],
    )
    def test_carb_share_plateau_boundaries(self, share, expected_points):
        # Build a meal with a chosen carbohydrate share of macronutrient energy.
        macro_kcal = 800.0
        carb_kcal = macro_kcal * share / 100.0
        remaining = macro_kcal - carb_kcal
        meal = totals(
            calories=macro_kcal,
            carbs_g=carb_kcal / 4.0,
            protein_g=(remaining / 2) / 4.0,
            fat_g=(remaining / 2) / 9.0,
        )
        assert component(meal_balance_score(meal), "carb_share")["points"] == pytest.approx(
            expected_points, abs=0.3
        )


class TestScoreComposition:
    def test_balanced_meal_scores_near_the_top(self):
        result = meal_balance_score(BALANCED_MEAL)
        assert result["score"] >= 95
        assert result["grade_key"] == "excellent"

    def test_score_is_an_integer_between_zero_and_one_hundred(self):
        result = meal_balance_score(BALANCED_MEAL)
        assert isinstance(result["score"], int)
        assert 0 <= result["score"] <= 100

    def test_worst_case_meal_scores_zero(self):
        # Pure sugar and salt: no protein, no fibre, extreme carbohydrate share,
        # extreme sugar, extreme sodium.
        meal = totals(calories=400.0, carbs_g=100.0, sugar_g=100.0, sodium_mg=4000.0)
        assert meal_balance_score(meal)["score"] == 0

    def test_component_points_sum_to_the_score(self):
        result = meal_balance_score(BALANCED_MEAL)
        assert sum(item["points"] for item in result["components"]) == pytest.approx(
            result["score"], abs=0.5
        )

    def test_score_is_portion_independent(self):
        doubled = {key: value * 2 for key, value in BALANCED_MEAL.items()}
        tenfold = {key: value * 10 for key, value in BALANCED_MEAL.items()}
        base = meal_balance_score(BALANCED_MEAL)["score"]
        assert meal_balance_score(doubled)["score"] == base
        assert meal_balance_score(tenfold)["score"] == base

    def test_adding_protein_never_lowers_the_score_below_the_protein_target(self):
        previous = -1
        for protein in (0, 5, 10, 15, 20, 25):
            meal = totals(calories=500.0, carbs_g=62.5, protein_g=protein, fat_g=16.67, fiber_g=7.5)
            score = meal_balance_score(meal)["score"]
            assert score >= previous
            previous = score

    def test_adding_sugar_never_raises_the_score(self):
        previous = 101
        for sugar in (0, 10, 20, 30, 40, 50):
            meal = totals(
                calories=500.0, carbs_g=62.5, protein_g=25.0, fat_g=16.67, fiber_g=7.5, sugar_g=sugar
            )
            score = meal_balance_score(meal)["score"]
            assert score <= previous
            previous = score

    def test_result_is_deterministic(self):
        first = meal_balance_score(BALANCED_MEAL)
        for _ in range(25):
            assert meal_balance_score(BALANCED_MEAL) == first

    def test_the_weakest_component_is_identified(self):
        meal = totals(calories=500.0, carbs_g=62.5, protein_g=1.0, fat_g=16.67, fiber_g=7.5)
        result = meal_balance_score(meal)
        assert result["weakest_component"] == "protein"
        assert "protein" in result["suggestion"].lower()

    def test_a_well_balanced_meal_gets_a_positive_message(self):
        assert "balanced" in meal_balance_score(BALANCED_MEAL)["suggestion"].lower()


class TestGradeBands:
    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "score,expected",
        [
            (100, "excellent"),
            (86, "excellent"),
            (85, "excellent"),  # on the boundary
            (84, "good"),       # just below
            (70, "good"),
            (69, "fair"),
            (55, "fair"),
            (54, "limited"),
            (40, "limited"),
            (39, "poor"),
            (0, "poor"),
        ],
    )
    def test_grade_boundaries(self, score, expected):
        assert grade_for(score)[0] == expected

    def test_grade_label_is_human_readable(self):
        assert grade_for(90)[1] == "Excellent"
        assert grade_for(10)[1] == "Poor"


class TestUnscorableMeals:
    def test_an_empty_meal_is_not_scored(self):
        result = meal_balance_score(zero_totals())
        assert result["score"] is None
        assert result["scorable"] is False
        assert result["grade_key"] == "no_data"
        assert result["components"] == []
        assert "kcal" in result["reason"]

    @pytest.mark.boundary
    def test_energy_floor_boundary(self):
        just_below = totals(calories=MIN_SCORABLE_CALORIES - 0.1, carbs_g=4.0)
        exactly_on = totals(calories=MIN_SCORABLE_CALORIES, carbs_g=4.0, protein_g=1.0, fat_g=0.5)
        assert meal_balance_score(just_below)["scorable"] is False
        assert meal_balance_score(exactly_on)["scorable"] is True

    def test_score_or_none_helper(self):
        assert score_or_none(None) is None
        assert score_or_none({}) is None
        assert score_or_none({"calories": 100}) is None  # incomplete mapping
        assert isinstance(score_or_none(BALANCED_MEAL), int)


class TestScoringRejectsBadInput:
    @pytest.mark.negative
    def test_missing_nutrient_is_rejected(self):
        incomplete = dict(BALANCED_MEAL)
        del incomplete["sodium_mg"]
        with pytest.raises(ScoringError):
            meal_balance_score(incomplete)

    @pytest.mark.negative
    def test_negative_nutrient_is_rejected(self):
        with pytest.raises(ScoringError):
            meal_balance_score(dict(BALANCED_MEAL, protein_g=-1))

    @pytest.mark.negative
    @pytest.mark.parametrize("value", [None, "many", float("nan"), float("inf")])
    def test_non_numeric_nutrient_is_rejected(self, value):
        with pytest.raises(ScoringError):
            meal_balance_score(dict(BALANCED_MEAL, calories=value))

    def test_the_input_mapping_is_not_mutated(self):
        snapshot = dict(BALANCED_MEAL)
        meal_balance_score(BALANCED_MEAL)
        assert BALANCED_MEAL == snapshot


class TestRealisticMeals:
    """Sanity checks against recognisable meals, so the scale means something."""

    def test_dal_roti_and_salad_scores_well(self):
        meal = totals(
            calories=520.0, carbs_g=72.0, protein_g=21.0, fat_g=13.0,
            sugar_g=6.0, fiber_g=14.0, sodium_mg=520.0,
        )
        assert meal_balance_score(meal)["score"] >= 70

    def test_cola_and_crisps_scores_far_below_a_balanced_meal(self):
        # Sodium still scores well here because the metric is calorie-normalised
        # and this meal is energy-dense; protein, fibre and sugar carry the loss.
        meal = totals(
            calories=430.0, carbs_g=60.0, protein_g=4.0, fat_g=19.0,
            sugar_g=39.0, fiber_g=1.7, sodium_mg=295.0,
        )
        result = meal_balance_score(meal)
        assert result["score"] <= 55
        assert result["grade_key"] in {"fair", "limited", "poor"}
        assert meal_balance_score(BALANCED_MEAL)["score"] - result["score"] >= 30

    def test_plain_white_rice_is_mid_range(self):
        meal = totals(
            calories=205.0, carbs_g=45.0, protein_g=4.3, fat_g=0.4,
            sugar_g=0.1, fiber_g=0.6, sodium_mg=2.0,
        )
        score = meal_balance_score(meal)["score"]
        assert 20 <= score <= 70, score
