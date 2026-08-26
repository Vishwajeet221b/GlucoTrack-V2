"""Unit tests for the daily carbohydrate budget - the application's headline feature.

The status bands are a textbook boundary-value problem: three thresholds at 70,
90 and 100 percent, each inclusive at the top of its band.  Every one of those
boundaries is tested on the value, just below it and just above it.
"""

from __future__ import annotations

import pytest

from app.core.nutrition import (
    CARB_STATUS_COMFORTABLE,
    CARB_STATUS_NEAR_LIMIT,
    CARB_STATUS_ON_TRACK,
    CARB_STATUS_OVER_BUDGET,
    NutritionCalculationError,
    carb_budget,
    classify_carb_status,
    nutrient_progress,
)

pytestmark = pytest.mark.unit


class TestCarbBudgetArithmetic:
    def test_typical_day(self):
        budget = carb_budget(200, 150)
        assert budget["target_g"] == 200.0
        assert budget["consumed_g"] == 150.0
        assert budget["remaining_g"] == 50.0
        assert budget["over_by_g"] == 0.0
        assert budget["percent_used"] == 75.0
        assert budget["status"] == CARB_STATUS_ON_TRACK
        assert budget["is_over_budget"] is False

    def test_nothing_eaten_yet(self):
        budget = carb_budget(200, 0)
        assert budget["percent_used"] == 0.0
        assert budget["remaining_g"] == 200.0
        assert budget["status"] == CARB_STATUS_COMFORTABLE

    def test_exactly_on_target(self):
        budget = carb_budget(200, 200)
        assert budget["percent_used"] == 100.0
        assert budget["remaining_g"] == 0.0
        assert budget["over_by_g"] == 0.0
        assert budget["status"] == CARB_STATUS_NEAR_LIMIT
        assert budget["is_over_budget"] is False

    def test_over_budget_reports_overshoot_not_negative_remaining(self):
        budget = carb_budget(200, 260)
        assert budget["remaining_g"] == 0.0
        assert budget["over_by_g"] == 60.0
        assert budget["percent_used"] == 130.0
        assert budget["status"] == CARB_STATUS_OVER_BUDGET
        assert budget["is_over_budget"] is True

    def test_percent_is_capped_for_drawing_but_not_for_reporting(self):
        budget = carb_budget(100, 250)
        assert budget["percent_used"] == 250.0
        assert budget["percent_used_capped"] == 100.0

    def test_remaining_plus_consumed_equals_target_when_under(self):
        for consumed in (0, 1, 37.4, 99.9, 150):
            budget = carb_budget(200, consumed)
            assert budget["remaining_g"] + budget["consumed_g"] == pytest.approx(200.0, abs=0.1)

    def test_values_are_rounded_to_one_decimal(self):
        budget = carb_budget(173, 91.4567)
        assert budget["consumed_g"] == 91.5
        assert budget["percent_used"] == 52.9

    def test_message_and_label_match_the_status(self):
        budget = carb_budget(100, 120)
        assert "past" in budget["message"].lower()
        assert budget["status_label"] == "Over budget"

    @pytest.mark.negative
    @pytest.mark.parametrize("target", [0, -1, -200])
    def test_non_positive_target_is_rejected(self, target):
        with pytest.raises(NutritionCalculationError) as info:
            carb_budget(target, 10)
        assert info.value.code == "invalid_target"

    @pytest.mark.negative
    def test_negative_consumption_is_rejected(self):
        with pytest.raises(NutritionCalculationError) as info:
            carb_budget(200, -1)
        assert info.value.code == "negative_consumed"

    @pytest.mark.negative
    @pytest.mark.parametrize("value", [None, "some", float("nan"), float("inf")])
    def test_non_numeric_inputs_are_rejected(self, value):
        with pytest.raises(NutritionCalculationError):
            carb_budget(200, value)


class TestCarbStatusBoundaries:
    """Boundary-value analysis on the 70 / 90 / 100 percent thresholds."""

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "percent,expected",
        [
            (0.0, CARB_STATUS_COMFORTABLE),
            (0.1, CARB_STATUS_COMFORTABLE),
            (69.9, CARB_STATUS_COMFORTABLE),
            (70.0, CARB_STATUS_COMFORTABLE),   # on the boundary: still comfortable
            (70.1, CARB_STATUS_ON_TRACK),      # just above
            (89.9, CARB_STATUS_ON_TRACK),
            (90.0, CARB_STATUS_ON_TRACK),      # on the boundary
            (90.1, CARB_STATUS_NEAR_LIMIT),    # just above
            (99.9, CARB_STATUS_NEAR_LIMIT),
            (100.0, CARB_STATUS_NEAR_LIMIT),   # on the boundary - not over yet
            (100.1, CARB_STATUS_OVER_BUDGET),  # just above
            (250.0, CARB_STATUS_OVER_BUDGET),
        ],
    )
    def test_classification_at_each_boundary(self, percent, expected):
        assert classify_carb_status(percent) == expected

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "target,consumed,expected",
        [
            (200, 140, CARB_STATUS_COMFORTABLE),   # exactly 70%
            (200, 139.9, CARB_STATUS_COMFORTABLE), # 69.95% -> rounds to 70.0, still in band
            (200, 140.4, CARB_STATUS_ON_TRACK),    # 70.2% -> just past the band
            (200, 180, CARB_STATUS_ON_TRACK),      # exactly 90%
            (200, 200, CARB_STATUS_NEAR_LIMIT),    # exactly 100%
            (200, 200.01, CARB_STATUS_NEAR_LIMIT), # 100.005% rounds to 100.0
            (200, 201, CARB_STATUS_OVER_BUDGET),   # 100.5%
        ],
    )
    def test_end_to_end_classification_uses_the_rounded_percentage(self, target, consumed, expected):
        budget = carb_budget(target, consumed)
        assert budget["status"] == expected

    @pytest.mark.boundary
    def test_status_agrees_with_the_percentage_shown_to_the_user(self):
        # The badge is derived from the same rounded number the UI prints, so the
        # two can never disagree.
        for consumed in (139.99, 140.0, 140.01, 179.99, 180.0, 180.01, 199.99, 200.0, 200.01):
            budget = carb_budget(200, consumed)
            assert budget["status"] == classify_carb_status(budget["percent_used"])


class TestNutrientProgress:
    def test_limit_nutrient_under_goal_is_met(self):
        progress = nutrient_progress(1500, 2000, is_limit=True)
        assert progress["status"] == "met"
        assert progress["remaining"] == 500.0
        assert progress["percent"] == 75.0

    def test_limit_nutrient_over_goal_is_over(self):
        progress = nutrient_progress(2500, 2000, is_limit=True)
        assert progress["status"] == "over"
        assert progress["over_by"] == 500.0
        assert progress["remaining"] == 0.0

    def test_target_nutrient_below_goal_is_under(self):
        progress = nutrient_progress(20, 30, is_limit=False)
        assert progress["status"] == "under"
        assert progress["remaining"] == 10.0

    def test_target_nutrient_at_goal_is_met(self):
        assert nutrient_progress(30, 30, is_limit=False)["status"] == "met"

    def test_target_nutrient_above_goal_is_met(self):
        progress = nutrient_progress(45, 30, is_limit=False)
        assert progress["status"] == "met"
        assert progress["percent"] == 150.0

    @pytest.mark.boundary
    @pytest.mark.parametrize(
        "consumed,goal,is_limit,expected",
        [
            (1999.9, 2000, True, "met"),
            (2000, 2000, True, "met"),      # exactly at a limit is acceptable
            (2000.1, 2000, True, "met"),    # 100.005% rounds to 100.0, still met
            (2002, 2000, True, "over"),     # 100.1% is over
            (29.9, 30, False, "under"),
            (30, 30, False, "met"),         # exactly at a target counts
            (30.1, 30, False, "met"),
        ],
    )
    def test_goal_boundaries(self, consumed, goal, is_limit, expected):
        assert nutrient_progress(consumed, goal, is_limit)["status"] == expected

    @pytest.mark.negative
    def test_zero_goal_is_rejected(self):
        with pytest.raises(NutritionCalculationError) as info:
            nutrient_progress(10, 0, is_limit=True)
        assert info.value.code == "invalid_goal"

    @pytest.mark.negative
    def test_negative_consumption_is_rejected(self):
        with pytest.raises(NutritionCalculationError):
            nutrient_progress(-1, 100, is_limit=True)
