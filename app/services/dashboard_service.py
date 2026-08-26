"""Assembles the daily dashboard and the seven-day history.

This layer only *arranges* data: every number it reports comes from the pure
functions in ``app.core``.  That separation is what makes the dashboard testable
at two levels - the maths in unit tests, the assembly in integration tests.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from ..core.constants import (
    HISTORY_WINDOW_DAYS,
    LIMIT_NUTRIENTS,
    MEAL_LABELS,
    MEAL_TYPES,
    NUTRIENT_KEYS,
    NUTRIENT_LABELS,
    NUTRIENT_UNITS,
)
from ..core.history import build_series, summarise_series
from ..core.nutrition import (
    carb_budget,
    macro_energy_split,
    net_carbs,
    nutrient_progress,
    sum_nutrition,
    zero_totals,
)
from ..core.scoring import meal_balance_score
from ..models import Goal, MealEntry, User
from . import entry_service


def _totals_from(entries: List[MealEntry]) -> Dict[str, float]:
    if not entries:
        return zero_totals()
    return sum_nutrition([entry.nutrition_exact for entry in entries])


def build_meal_block(meal_type: str, entries: List[MealEntry]) -> Dict[str, Any]:
    totals = _totals_from(entries)
    score = meal_balance_score(totals)
    return {
        "meal_type": meal_type,
        "label": MEAL_LABELS[meal_type],
        "entries": [entry.to_dict() for entry in entries],
        "entry_count": len(entries),
        "totals": totals,
        "balance": score,
        "is_empty": not entries,
    }


def goal_progress_block(totals: Dict[str, float], goal: Goal) -> List[Dict[str, Any]]:
    targets = goal.as_targets()
    rows = []
    for key in NUTRIENT_KEYS:
        target = targets.get(key) or 0.0
        if target <= 0:
            continue
        progress = nutrient_progress(totals[key], target, is_limit=key in LIMIT_NUTRIENTS)
        progress.update(
            {
                "key": key,
                "label": NUTRIENT_LABELS[key],
                "unit": NUTRIENT_UNITS[key],
            }
        )
        rows.append(progress)
    return rows


def build_day(user: User, day: date) -> Dict[str, Any]:
    """Everything the dashboard needs for a single date."""
    entries = entry_service.entries_for_day(user.id, day)
    grouped = entry_service.group_by_meal(entries)
    meals = [build_meal_block(meal, grouped.get(meal, [])) for meal in MEAL_TYPES]
    totals = _totals_from(entries)
    goal = user.goal

    payload: Dict[str, Any] = {
        "date": day.isoformat(),
        "date_label": day.strftime("%A, %d %B %Y"),
        "is_today": day == date.today(),
        "entry_count": len(entries),
        "has_entries": bool(entries),
        "meals": meals,
        "totals": totals,
        "net_carbs_g": net_carbs(totals),
        "macro_split": macro_energy_split(totals),
        "day_balance": meal_balance_score(totals),
    }
    if goal is not None:
        payload["goals"] = goal.to_dict()
        payload["carb_budget"] = carb_budget(goal.carbs_g, totals["carbs_g"])
        payload["goal_progress"] = goal_progress_block(totals, goal)
    else:
        payload["goals"] = None
        payload["carb_budget"] = None
        payload["goal_progress"] = []
    return payload


def build_history(
    user: User, end_date: date, days: int = HISTORY_WINDOW_DAYS
) -> Dict[str, Any]:
    """Series + summary for the progress page."""
    from ..core.history import date_window

    window = date_window(end_date, days)
    entries = entry_service.entries_between(user.id, window[0], window[-1])

    grouped: Dict[date, List[MealEntry]] = {}
    for entry in entries:
        grouped.setdefault(entry.log_date, []).append(entry)
    totals_by_date = {day: _totals_from(rows) for day, rows in grouped.items()}

    goal = user.goal
    targets: Optional[Dict[str, float]] = goal.as_targets() if goal else None
    carb_target = float(goal.carbs_g) if goal else None

    series = build_series(totals_by_date, end_date, days, carb_target_g=carb_target)
    for day_entry in series:
        day_entry["balance_score"] = meal_balance_score(day_entry["totals"])["score"]

    summary = summarise_series(series, targets)
    return {
        "start_date": window[0].isoformat(),
        "end_date": window[-1].isoformat(),
        "days": days,
        "series": series,
        "summary": summary,
        "goals": goal.to_dict() if goal else None,
        "nutrient_labels": NUTRIENT_LABELS,
        "nutrient_units": NUTRIENT_UNITS,
    }
