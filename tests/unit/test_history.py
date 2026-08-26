"""Unit tests for the seven-day history window and its summary."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.core.history import (
    MAX_WINDOW_DAYS,
    MIN_WINDOW_DAYS,
    HistoryError,
    build_series,
    date_window,
    summarise_series,
)
from app.core.nutrition import zero_totals

pytestmark = pytest.mark.unit

END = date(2026, 8, 19)


def totals(**overrides):
    base = zero_totals()
    base.update(overrides)
    return base


class TestDateWindow:
    def test_default_window_is_seven_days_ending_today(self):
        window = date_window(END)
        assert len(window) == 7
        assert window[-1] == END
        assert window[0] == date(2026, 8, 13)

    def test_window_is_ascending_and_contiguous(self):
        window = date_window(END, 14)
        assert window == sorted(window)
        for earlier, later in zip(window, window[1:]):
            assert later - earlier == timedelta(days=1)

    @pytest.mark.boundary
    @pytest.mark.parametrize("days", [MIN_WINDOW_DAYS, 2, 7, 30, MAX_WINDOW_DAYS])
    def test_accepted_window_sizes(self, days):
        assert len(date_window(END, days)) == days

    @pytest.mark.boundary
    @pytest.mark.parametrize("days", [MIN_WINDOW_DAYS - 1, 0, -7, MAX_WINDOW_DAYS + 1, 1000])
    def test_rejected_window_sizes(self, days):
        with pytest.raises(HistoryError):
            date_window(END, days)

    @pytest.mark.negative
    @pytest.mark.parametrize("days", [7.5, "7", None, True])
    def test_non_integer_window_size_is_rejected(self, days):
        with pytest.raises(HistoryError):
            date_window(END, days)

    @pytest.mark.negative
    def test_non_date_end_is_rejected(self):
        with pytest.raises(HistoryError):
            date_window("2026-08-19")

    def test_a_window_crossing_a_month_boundary(self):
        window = date_window(date(2026, 3, 2), 5)
        assert window[0] == date(2026, 2, 26)

    def test_a_window_crossing_a_leap_day(self):
        window = date_window(date(2024, 3, 1), 3)
        assert window == [date(2024, 2, 28), date(2024, 2, 29), date(2024, 3, 1)]


class TestBuildSeries:
    def test_no_data_gives_a_full_window_of_zeroes(self):
        series = build_series({}, END, 7)
        assert len(series) == 7
        assert all(entry["logged"] is False for entry in series)
        assert all(entry["totals"] == zero_totals() for entry in series)

    def test_gaps_are_filled_so_days_never_shift(self):
        series = build_series({END: totals(calories=500.0, carbs_g=60.0)}, END, 7)
        assert [entry["logged"] for entry in series] == [False] * 6 + [True]
        assert series[-1]["date"] == END.isoformat()

    def test_each_entry_carries_display_labels(self):
        entry = build_series({}, END, 1)[0]
        assert entry["date"] == "2026-08-19"
        assert entry["weekday"] == "Wed"
        assert entry["day_of_month"] == 19
        assert "Aug" in entry["label"]

    def test_carb_percentage_is_computed_when_a_target_is_given(self):
        series = build_series({END: totals(carbs_g=150.0)}, END, 1, carb_target_g=200)
        assert series[0]["carb_percent"] == 75.0
        assert series[0]["carb_status"] == "on_track"
        assert series[0]["within_carb_budget"] is True

    def test_over_budget_day_is_flagged(self):
        series = build_series({END: totals(carbs_g=260.0)}, END, 1, carb_target_g=200)
        assert series[0]["carb_percent"] == 130.0
        assert series[0]["carb_status"] == "over_budget"
        assert series[0]["within_carb_budget"] is False

    def test_without_a_target_carb_fields_are_none(self):
        series = build_series({END: totals(carbs_g=150.0)}, END, 1)
        assert series[0]["carb_percent"] is None
        assert series[0]["carb_status"] is None

    def test_unlogged_days_have_no_carb_status_even_with_a_target(self):
        series = build_series({}, END, 3, carb_target_g=200)
        assert all(entry["carb_status"] is None for entry in series)

    def test_data_outside_the_window_is_ignored(self):
        outside = END - timedelta(days=30)
        series = build_series({outside: totals(calories=999.0)}, END, 7)
        assert all(entry["totals"]["calories"] == 0.0 for entry in series)

    def test_values_are_rounded_for_display(self):
        series = build_series({END: totals(carbs_g=60.4567)}, END, 1)
        assert series[0]["totals"]["carbs_g"] == 60.5


class TestSummariseSeries:
    def _week(self):
        data = {
            END - timedelta(days=offset): totals(
                calories=2000.0 - offset * 100,
                carbs_g=200.0 - offset * 10,
                protein_g=90.0,
                fat_g=70.0,
                sugar_g=40.0,
                fiber_g=25.0,
                sodium_mg=1800.0,
            )
            for offset in range(3)
        }
        return build_series(data, END, 7, carb_target_g=200)

    def test_empty_window_summary(self):
        summary = summarise_series(build_series({}, END, 7))
        assert summary["days_logged"] == 0
        assert summary["days_in_window"] == 7
        assert summary["has_data"] is False
        assert summary["averages"] == zero_totals()

    def test_averages_use_logged_days_only(self):
        summary = summarise_series(self._week())
        assert summary["days_logged"] == 3
        # calories: 2000, 1900, 1800 -> mean 1900
        assert summary["averages"]["calories"] == 1900.0

    def test_days_within_budget_counted(self):
        summary = summarise_series(self._week())
        # 200, 190, 180 g against a 200 g target: all three are within budget
        assert summary["days_within_carb_budget"] == 3

    def test_days_over_budget_are_not_counted_as_within(self):
        data = {END: totals(carbs_g=250.0), END - timedelta(days=1): totals(carbs_g=100.0)}
        summary = summarise_series(build_series(data, END, 7, carb_target_g=200))
        assert summary["days_logged"] == 2
        assert summary["days_within_carb_budget"] == 1

    def test_goal_comparison_is_included_when_goals_are_supplied(self):
        goals = {
            "calories": 2000, "carbs_g": 200, "protein_g": 100,
            "fat_g": 70, "sugar_g": 50, "fiber_g": 28, "sodium_mg": 2000,
        }
        summary = summarise_series(self._week(), goals)
        comparison = summary["goal_comparison"]
        assert comparison["calories"]["goal"] == 2000.0
        assert comparison["calories"]["average"] == 1900.0
        assert comparison["calories"]["percent"] == 95.0

    def test_summary_is_stable_across_calls(self):
        series = self._week()
        assert summarise_series(series) == summarise_series(series)
