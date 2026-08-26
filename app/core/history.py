"""Seven-day history aggregation.

Pure functions over ``{date: totals}`` mappings.  The important behaviour is
gap-filling: a window must contain every date in the range, including days the
user logged nothing, otherwise a chart silently shifts its bars and lies about
which day was which.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List, Mapping, Optional, Sequence

from .constants import DEFAULT_NDIGITS, HISTORY_WINDOW_DAYS, NUTRIENT_KEYS
from .nutrition import classify_carb_status, zero_totals

MIN_WINDOW_DAYS = 1
MAX_WINDOW_DAYS = 90


class HistoryError(ValueError):
    """Raised for an impossible history window."""


def date_window(end_date: date, days: int = HISTORY_WINDOW_DAYS) -> List[date]:
    """Ascending list of ``days`` dates ending on (and including) ``end_date``."""
    if not isinstance(end_date, date):
        raise HistoryError("end_date must be a date")
    if not isinstance(days, int) or isinstance(days, bool):
        raise HistoryError("days must be an integer")
    if days < MIN_WINDOW_DAYS or days > MAX_WINDOW_DAYS:
        raise HistoryError(f"days must be between {MIN_WINDOW_DAYS} and {MAX_WINDOW_DAYS}")
    start = end_date - timedelta(days=days - 1)
    return [start + timedelta(days=offset) for offset in range(days)]


def build_series(
    totals_by_date: Mapping[date, Mapping[str, float]],
    end_date: date,
    days: int = HISTORY_WINDOW_DAYS,
    carb_target_g: Optional[float] = None,
) -> List[Dict[str, object]]:
    """One entry per day in the window, oldest first, gaps filled with zeros."""
    series: List[Dict[str, object]] = []
    for day in date_window(end_date, days):
        raw = totals_by_date.get(day)
        totals = {key: round(float(raw.get(key, 0.0)), DEFAULT_NDIGITS) for key in NUTRIENT_KEYS} if raw else zero_totals()
        logged = any(value > 0 for value in totals.values())
        entry: Dict[str, object] = {
            "date": day.isoformat(),
            "weekday": day.strftime("%a"),
            "day_of_month": day.day,
            "label": day.strftime("%d %b"),
            "totals": totals,
            "logged": logged,
        }
        if carb_target_g and carb_target_g > 0:
            percent = round(totals["carbs_g"] / float(carb_target_g) * 100.0, DEFAULT_NDIGITS)
            entry["carb_percent"] = percent
            entry["carb_status"] = classify_carb_status(percent) if logged else None
            entry["within_carb_budget"] = logged and percent <= 100.0
        else:
            entry["carb_percent"] = None
            entry["carb_status"] = None
            entry["within_carb_budget"] = None
        series.append(entry)
    return series


def summarise_series(
    series: Sequence[Mapping[str, object]],
    goals: Optional[Mapping[str, float]] = None,
) -> Dict[str, object]:
    """Averages and streak-style counts over a built series.

    Averages are taken over **logged days only** - dividing by seven when a user
    logged three days would make every average look like a failure.
    """
    logged = [day for day in series if day.get("logged")]
    averages = zero_totals()
    if logged:
        for day in logged:
            totals = day["totals"]  # type: ignore[index]
            for key in NUTRIENT_KEYS:
                averages[key] += float(totals[key])
        averages = {
            key: round(value / len(logged), DEFAULT_NDIGITS) for key, value in averages.items()
        }

    within_budget = sum(1 for day in logged if day.get("within_carb_budget") is True)
    best_day = None
    if logged and goals and goals.get("carbs_g"):
        best_day = min(
            logged,
            key=lambda day: abs(float(day["carb_percent"] or 0) - 100.0)
            if (day.get("carb_percent") or 0) <= 100
            else 1000.0,
        )["date"]

    summary: Dict[str, object] = {
        "days_in_window": len(series),
        "days_logged": len(logged),
        "days_within_carb_budget": within_budget,
        "averages": averages,
        "best_carb_day": best_day,
        "has_data": bool(logged),
    }
    if goals:
        summary["goal_comparison"] = {
            key: {
                "average": averages[key],
                "goal": round(float(goals[key]), DEFAULT_NDIGITS),
                "percent": round(averages[key] / float(goals[key]) * 100.0, DEFAULT_NDIGITS)
                if float(goals.get(key) or 0) > 0
                else None,
            }
            for key in NUTRIENT_KEYS
            if goals.get(key)
        }
    return summary
