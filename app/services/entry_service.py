"""Meal-entry create / read / update / delete, always scoped to one user."""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Mapping, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from ..core.constants import MEAL_TYPES
from ..errors import Conflict, NotFound
from ..extensions import db
from ..models import MealEntry
from .food_service import get_visible_food


def get_own_entry(entry_id: int, user_id: int) -> MealEntry:
    """Fetch an entry belonging to this user, or raise 404.

    Another user's entry raises 404, not 403: confirming that an id exists would
    let an attacker enumerate other people's log entries.
    """
    entry = db.session.get(MealEntry, entry_id)
    if entry is None or entry.user_id != user_id:
        raise NotFound("That log entry could not be found.", code="entry_not_found")
    return entry


def count_entries_for_day(user_id: int, day: date) -> int:
    return db.session.scalar(
        select(func.count())
        .select_from(MealEntry)
        .where(MealEntry.user_id == user_id, MealEntry.log_date == day)
    ) or 0


def create_entry(user_id: int, data: Mapping[str, Any], max_per_day: int = 60) -> MealEntry:
    food = get_visible_food(int(data["food_id"]), user_id)
    day = data["log_date"]
    if count_entries_for_day(user_id, day) >= max_per_day:
        raise Conflict(
            f"You already have {max_per_day} entries logged for {day.isoformat()}.",
            code="daily_entry_limit",
        )
    entry = MealEntry(
        user_id=user_id,
        food_id=food.id,
        log_date=day,
        meal_type=data["meal_type"],
        quantity=float(data["quantity"]),
        unit=data["unit"],
        note=data.get("note"),
    )
    # Validate the quantity/unit/serving combination before writing.
    entry.food = food
    entry.nutrition  # raises NutritionCalculationError for impossible combinations
    db.session.add(entry)
    db.session.commit()
    return entry


def update_entry(entry: MealEntry, data: Mapping[str, Any]) -> MealEntry:
    entry.meal_type = data["meal_type"]
    entry.quantity = float(data["quantity"])
    entry.unit = data["unit"]
    if data.get("log_date"):
        entry.log_date = data["log_date"]
    entry.note = data.get("note")
    entry.nutrition  # revalidate the new quantity/unit against the food
    db.session.commit()
    return entry


def delete_entry(entry: MealEntry) -> None:
    db.session.delete(entry)
    db.session.commit()


def entries_for_day(user_id: int, day: date) -> List[MealEntry]:
    """Every entry on one date, with its food eagerly loaded.

    ``joinedload`` matters here: every entry's nutrition is derived from its
    food, so a lazy relationship would issue one extra SELECT per entry (the
    classic N+1 problem). ``tests/performance`` asserts the query count directly,
    which is what caught this.
    """
    return list(
        db.session.execute(
            select(MealEntry)
            .options(joinedload(MealEntry.food))
            .where(MealEntry.user_id == user_id, MealEntry.log_date == day)
            .order_by(MealEntry.meal_type.asc(), MealEntry.id.asc())
        ).scalars()
    )


def entries_between(user_id: int, start: date, end: date) -> List[MealEntry]:
    """Every entry in a date range, with foods eagerly loaded (see above)."""
    return list(
        db.session.execute(
            select(MealEntry)
            .options(joinedload(MealEntry.food))
            .where(
                MealEntry.user_id == user_id,
                MealEntry.log_date >= start,
                MealEntry.log_date <= end,
            )
            .order_by(MealEntry.log_date.asc(), MealEntry.id.asc())
        ).scalars()
    )


def group_by_meal(entries: List[MealEntry]) -> Dict[str, List[MealEntry]]:
    grouped: Dict[str, List[MealEntry]] = {meal: [] for meal in MEAL_TYPES}
    for entry in entries:
        grouped.setdefault(entry.meal_type, []).append(entry)
    return grouped


def logged_dates(user_id: int, start: date, end: date) -> List[date]:
    rows = db.session.execute(
        select(MealEntry.log_date)
        .where(
            MealEntry.user_id == user_id,
            MealEntry.log_date >= start,
            MealEntry.log_date <= end,
        )
        .distinct()
        .order_by(MealEntry.log_date.asc())
    ).scalars()
    return list(rows)


def first_logged_date(user_id: int) -> Optional[date]:
    return db.session.scalar(
        select(func.min(MealEntry.log_date)).where(MealEntry.user_id == user_id)
    )


def total_entry_count(user_id: int) -> int:
    return db.session.scalar(
        select(func.count()).select_from(MealEntry).where(MealEntry.user_id == user_id)
    ) or 0
