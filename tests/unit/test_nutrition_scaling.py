"""Unit tests for serving/quantity arithmetic and nutrient aggregation.

No application, no database, no request context - these call the pure functions
in ``app.core.nutrition`` directly.
"""

from __future__ import annotations

import math

import pytest

from app.core.constants import NUTRIENT_KEYS
from app.core.nutrition import (
    MAX_QUANTITY_GRAMS,
    MAX_QUANTITY_SERVINGS,
    MIN_QUANTITY,
    NutritionCalculationError,
    macro_energy_split,
    net_carbs,
    quantity_to_grams,
    scale_per_100g,
    sum_nutrition,
    zero_totals,
)

pytestmark = pytest.mark.unit


# A stand-in food: 100 g of chapati-like values, easy to reason about by hand.
CHAPATI_PER_100G = {
    "calories": 262.7,
    "carbs_g": 56.6,
    "protein_g": 7.9,
    "fat_g": 3.6,
    "sugar_g": 1.4,
    "fiber_g": 8.5,
    "sodium_mg": 243.8,
}

ROUND_NUMBERS = {
    "calories": 200.0,
    "carbs_g": 50.0,
    "protein_g": 10.0,
    "fat_g": 5.0,
    "sugar_g": 4.0,
    "fiber_g": 6.0,
    "sodium_mg": 400.0,
}


class TestQuantityToGrams:
    def test_grams_pass_through_unchanged(self):
        assert quantity_to_grams(150, "g", 40) == 150.0

    def test_servings_multiply_by_serving_size(self):
        assert quantity_to_grams(2, "serving", 40) == 80.0

    def test_fractional_servings(self):
        assert quantity_to_grams(0.5, "serving", 150) == 75.0

    def test_serving_size_is_ignored_for_grams(self):
        # A nonsense serving size must not affect a gram-based quantity.
        assert quantity_to_grams(100, "g", 999999) == 100.0

    def test_string_numbers_are_accepted(self):
        assert quantity_to_grams("2.5", "serving", 40) == 100.0

    @pytest.mark.negative
    @pytest.mark.parametrize("unit", ["", "kg", "cups", "SERVING", "grams", None, 5])
    def test_unknown_unit_is_rejected(self, unit):
        with pytest.raises(NutritionCalculationError) as info:
            quantity_to_grams(1, unit, 40)
        assert info.value.code == "invalid_unit"

    @pytest.mark.negative
    @pytest.mark.parametrize("quantity", [0, -1, -0.0001, 0.09])
    def test_quantity_below_minimum_is_rejected(self, quantity):
        with pytest.raises(NutritionCalculationError) as info:
            quantity_to_grams(quantity, "g", 40)
        assert info.value.code == "quantity_too_small"

    @pytest.mark.negative
    @pytest.mark.parametrize("quantity", [None, "abc", "", True, False, [], {}])
    def test_non_numeric_quantity_is_rejected(self, quantity):
        with pytest.raises(NutritionCalculationError):
            quantity_to_grams(quantity, "g", 40)

    @pytest.mark.negative
    def test_nan_and_infinity_are_rejected(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with pytest.raises(NutritionCalculationError):
                quantity_to_grams(value, "g", 40)

    @pytest.mark.negative
    @pytest.mark.parametrize("serving_size", [0, -5, 2000.1, 5000])
    def test_invalid_serving_size_is_rejected_for_servings(self, serving_size):
        with pytest.raises(NutritionCalculationError) as info:
            quantity_to_grams(1, "serving", serving_size)
        assert info.value.code == "invalid_serving_size"

    @pytest.mark.negative
    def test_servings_resolving_past_the_gram_limit_are_rejected(self):
        # 40 servings x 200 g = 8000 g, over the 5000 g cap, even though 40 is
        # inside the servings cap on its own.
        with pytest.raises(NutritionCalculationError) as info:
            quantity_to_grams(40, "serving", 200)
        assert info.value.code == "quantity_too_large"

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "quantity,unit,serving,expected",
        [
            (MIN_QUANTITY, "g", 40, 0.1),
            (MIN_QUANTITY, "serving", 40, 4.0),
            (MAX_QUANTITY_GRAMS, "g", 40, 5000.0),
            (MAX_QUANTITY_SERVINGS, "serving", 100, 5000.0),
        ],
    )
    def test_values_exactly_on_the_boundary_are_accepted(self, quantity, unit, serving, expected):
        assert quantity_to_grams(quantity, unit, serving) == pytest.approx(expected)

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "quantity,unit,serving",
        [
            (MIN_QUANTITY - 0.01, "g", 40),
            (MAX_QUANTITY_GRAMS + 0.01, "g", 40),
            (MAX_QUANTITY_SERVINGS + 0.01, "serving", 10),
        ],
    )
    def test_values_just_outside_the_boundary_are_rejected(self, quantity, unit, serving):
        with pytest.raises(NutritionCalculationError):
            quantity_to_grams(quantity, unit, serving)


class TestScalePer100g:
    def test_one_hundred_grams_returns_the_source_values(self):
        result = scale_per_100g(ROUND_NUMBERS, 100)
        assert result == ROUND_NUMBERS

    def test_half_of_one_hundred_grams_halves_every_nutrient(self):
        result = scale_per_100g(ROUND_NUMBERS, 50)
        assert result == {key: value / 2 for key, value in ROUND_NUMBERS.items()}

    def test_double_scales_linearly(self):
        result = scale_per_100g(ROUND_NUMBERS, 200)
        assert result == {key: value * 2 for key, value in ROUND_NUMBERS.items()}

    def test_zero_grams_gives_all_zeroes(self):
        assert scale_per_100g(ROUND_NUMBERS, 0) == zero_totals()

    def test_rounds_to_one_decimal_by_default(self):
        result = scale_per_100g(CHAPATI_PER_100G, 40)
        assert result["carbs_g"] == 22.6  # 56.6 * 0.4 = 22.64
        assert result["calories"] == 105.1  # 262.7 * 0.4 = 105.08

    def test_unrounded_mode_keeps_full_precision(self):
        result = scale_per_100g(CHAPATI_PER_100G, 40, ndigits=None)
        assert result["carbs_g"] == pytest.approx(22.64)
        assert result["calories"] == pytest.approx(105.08)

    def test_returns_every_tracked_nutrient(self):
        assert set(scale_per_100g(ROUND_NUMBERS, 10).keys()) == set(NUTRIENT_KEYS)

    def test_scaling_is_linear_across_the_range(self):
        base = scale_per_100g(ROUND_NUMBERS, 10, ndigits=None)["carbs_g"]
        for multiplier in (2, 3, 7, 25):
            scaled = scale_per_100g(ROUND_NUMBERS, 10 * multiplier, ndigits=None)["carbs_g"]
            assert scaled == pytest.approx(base * multiplier)

    @pytest.mark.negative
    def test_missing_nutrient_key_is_rejected(self):
        incomplete = dict(ROUND_NUMBERS)
        del incomplete["fiber_g"]
        with pytest.raises(NutritionCalculationError) as info:
            scale_per_100g(incomplete, 100)
        assert info.value.code == "missing_nutrient"

    @pytest.mark.negative
    def test_negative_nutrient_value_is_rejected(self):
        bad = dict(ROUND_NUMBERS, protein_g=-1)
        with pytest.raises(NutritionCalculationError) as info:
            scale_per_100g(bad, 100)
        assert info.value.code == "negative_nutrient"

    @pytest.mark.negative
    def test_negative_grams_is_rejected(self):
        with pytest.raises(NutritionCalculationError) as info:
            scale_per_100g(ROUND_NUMBERS, -1)
        assert info.value.code == "negative_grams"


class TestSumNutrition:
    def test_empty_input_gives_zero_totals(self):
        assert sum_nutrition([]) == zero_totals()

    def test_single_item_is_returned_as_is(self):
        assert sum_nutrition([ROUND_NUMBERS]) == ROUND_NUMBERS

    def test_two_items_add_up(self):
        totals = sum_nutrition([ROUND_NUMBERS, ROUND_NUMBERS])
        assert totals["calories"] == 400.0
        assert totals["carbs_g"] == 100.0

    def test_missing_keys_are_treated_as_zero(self):
        totals = sum_nutrition([{"calories": 10.0}, {"carbs_g": 5.0}])
        assert totals["calories"] == 10.0
        assert totals["carbs_g"] == 5.0
        assert totals["sodium_mg"] == 0.0

    def test_summing_unrounded_then_rounding_avoids_drift(self):
        # Three portions of 33.333 g: rounding each first would lose precision.
        parts = [scale_per_100g(CHAPATI_PER_100G, 100 / 3, ndigits=None) for _ in range(3)]
        totals = sum_nutrition(parts)
        assert totals["carbs_g"] == pytest.approx(CHAPATI_PER_100G["carbs_g"], abs=0.05)

    def test_addition_is_order_independent(self):
        a = {"calories": 1.1, "carbs_g": 2.2, "protein_g": 0, "fat_g": 0, "sugar_g": 0, "fiber_g": 0, "sodium_mg": 0}
        b = {"calories": 3.3, "carbs_g": 4.4, "protein_g": 0, "fat_g": 0, "sugar_g": 0, "fiber_g": 0, "sodium_mg": 0}
        assert sum_nutrition([a, b]) == sum_nutrition([b, a])

    @pytest.mark.negative
    def test_non_numeric_value_is_rejected(self):
        with pytest.raises(NutritionCalculationError):
            sum_nutrition([{"calories": "lots"}])


class TestMacroEnergySplit:
    def test_shares_add_up_to_one_hundred(self):
        split = macro_energy_split(ROUND_NUMBERS)
        total = split["carbs_percent"] + split["protein_percent"] + split["fat_percent"]
        assert total == pytest.approx(100.0, abs=0.2)

    def test_all_carbohydrate_meal(self):
        split = macro_energy_split(dict(zero_totals(), carbs_g=50.0))
        assert split["carbs_percent"] == 100.0
        assert split["protein_percent"] == 0.0
        assert split["fat_percent"] == 0.0

    def test_fat_is_weighted_at_nine_kcal_per_gram(self):
        # 10 g carbohydrate (40 kcal) vs 10 g fat (90 kcal) -> 30.8% / 69.2%
        split = macro_energy_split(dict(zero_totals(), carbs_g=10.0, fat_g=10.0))
        assert split["carbs_percent"] == pytest.approx(30.8, abs=0.1)
        assert split["fat_percent"] == pytest.approx(69.2, abs=0.1)

    def test_empty_day_reports_zeros_rather_than_dividing_by_zero(self):
        split = macro_energy_split(zero_totals())
        assert split == {"carbs_percent": 0.0, "protein_percent": 0.0, "fat_percent": 0.0, "total_kcal": 0.0}


class TestNetCarbs:
    def test_subtracts_fibre(self):
        assert net_carbs({"carbs_g": 50.0, "fiber_g": 8.0}) == 42.0

    def test_never_goes_negative(self):
        assert net_carbs({"carbs_g": 3.0, "fiber_g": 9.0}) == 0.0

    def test_missing_fibre_is_zero(self):
        assert net_carbs({"carbs_g": 20.0}) == 20.0


class TestPurity:
    """These functions must be side-effect free and deterministic."""

    def test_input_mapping_is_not_mutated(self):
        source = dict(ROUND_NUMBERS)
        scale_per_100g(source, 250)
        assert source == ROUND_NUMBERS

    def test_repeated_calls_give_identical_results(self):
        first = scale_per_100g(CHAPATI_PER_100G, 137.5)
        for _ in range(50):
            assert scale_per_100g(CHAPATI_PER_100G, 137.5) == first

    def test_no_floating_point_surprises_in_output(self):
        for value in scale_per_100g(CHAPATI_PER_100G, 3.7).values():
            assert math.isfinite(value)
