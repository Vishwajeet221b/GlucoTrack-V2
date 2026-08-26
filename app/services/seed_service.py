"""Loading the shared food library from ``data/foods.csv``.

Seeding is **idempotent** and keyed on ``external_id``: running it twice inserts
nothing the second time, and running it after the CSV changes updates the
existing rows in place rather than creating duplicates.  That property matters
for tests, which seed a subset of the library into a fresh database repeatedly.
"""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional

from sqlalchemy import select

from ..core.constants import NUTRIENT_KEYS
from ..extensions import db
from ..models import Food

REQUIRED_COLUMNS = (
    "external_id",
    "name",
    "category",
    "source",
    "serving_description",
    "serving_size_g",
) + NUTRIENT_KEYS


@dataclass
class SeedResult:
    inserted: int = 0
    updated: int = 0
    skipped: int = 0
    problems: Optional[List[str]] = None

    def __post_init__(self) -> None:
        if self.problems is None:
            self.problems = []

    @property
    def total(self) -> int:
        return self.inserted + self.updated

    def summary(self) -> str:
        return (
            f"{self.inserted} inserted, {self.updated} updated, {self.skipped} skipped"
            + (f", {len(self.problems or [])} problems" if self.problems else "")
        )


class SeedError(RuntimeError):
    pass


def read_food_rows(csv_path: str) -> List[Dict[str, str]]:
    if not os.path.exists(csv_path):
        raise SeedError(
            f"food database file not found: {csv_path}\n"
            "Run 'python data/build_dataset.py' to generate it."
        )
    with open(csv_path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in REQUIRED_COLUMNS if column not in (reader.fieldnames or [])]
        if missing:
            raise SeedError(f"{csv_path} is missing required columns: {', '.join(missing)}")
        return [row for row in reader]


def seed_foods(
    csv_path: str, limit: Optional[int] = None, rows: Optional[Iterable[Dict[str, str]]] = None
) -> SeedResult:
    """Insert or update library foods. Custom foods are never touched."""
    data = list(rows) if rows is not None else read_food_rows(csv_path)
    if limit is not None:
        data = data[:limit]

    existing = {
        food.external_id: food
        for food in db.session.execute(
            select(Food).where(Food.owner_id.is_(None), Food.external_id.is_not(None))
        ).scalars()
    }

    result = SeedResult()
    for row in data:
        external_id = (row.get("external_id") or "").strip()
        name = (row.get("name") or "").strip()
        if not external_id or not name:
            result.skipped += 1
            result.problems.append(f"row without external_id or name: {row!r}")
            continue
        try:
            values = {key: float(row[key]) for key in NUTRIENT_KEYS}
            serving_size = float(row["serving_size_g"])
        except (KeyError, TypeError, ValueError) as error:
            result.skipped += 1
            result.problems.append(f"{name}: unreadable numeric value ({error})")
            continue

        food = existing.get(external_id)
        if food is None:
            food = Food(external_id=external_id, owner_id=None)
            db.session.add(food)
            result.inserted += 1
        else:
            result.updated += 1
        food.name = name
        food.category = (row.get("category") or "Other").strip() or "Other"
        food.source = (row.get("source") or "unknown").strip()
        food.source_ref = (row.get("source_ref") or "").strip()[:400] or None
        food.serving_description = (row.get("serving_description") or "1 serving").strip()
        food.serving_size_g = serving_size
        for key, value in values.items():
            setattr(food, key, value)

    db.session.commit()
    return result
