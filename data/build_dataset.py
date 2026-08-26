#!/usr/bin/env python3
"""Build ``data/foods.csv`` — GlucoTrack's local food database.

Run this only when the curation lists change:

    python data/build_dataset.py

The application itself never runs this script and never contacts a nutrition
API; it reads the generated CSV at seed time.  The generated file is committed
so the project stays reproducible offline.

Sources (both shipped under ``data/sources/``):
  * USDA National Nutrient Database for Standard Reference, Release 28 (SR28)
  * Indian Food Composition Tables 2017 (IFCT 2017)

Every output row carries ``source`` and ``source_ref`` columns so any number in
the application can be traced back to the record it came from.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
import unicodedata
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ifct  # noqa: E402
import sr28  # noqa: E402
from curation_ifct import (  # noqa: E402
    ENERGY_CHECK_EXEMPT_NAMES,
    IFCT_ENERGY_KJ_CORRECTIONS,
    IFCT_SELECTION,
)
from curation_recipes import RECIPES  # noqa: E402
from curation_usda import USDA_SELECTION  # noqa: E402

OUTPUT_FILE = os.path.join(HERE, "foods.csv")

NUTRIENT_KEYS = (
    "calories",
    "carbs_g",
    "protein_g",
    "fat_g",
    "sugar_g",
    "fiber_g",
    "sodium_mg",
)

CSV_COLUMNS = (
    "external_id",
    "name",
    "category",
    "source",
    "source_ref",
    "serving_description",
    "serving_size_g",
) + NUTRIENT_KEYS


def slugify(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return re.sub(r"-{2,}", "-", value)


class BuildError(RuntimeError):
    pass


class Resolver:
    """Resolves curation entries to concrete source records."""

    def __init__(self) -> None:
        self.usda = sr28.load_foods()
        self.ifct = ifct.load_foods()
        self.unresolved: List[str] = []
        self.corrections: Dict[str, str] = {}
        self._apply_ifct_corrections()

    def _apply_ifct_corrections(self) -> None:
        # 1. Explicit, individually justified errata.
        for code, (kilojoules, reason) in IFCT_ENERGY_KJ_CORRECTIONS.items():
            food = self.ifct.get(code)
            if food is None:
                continue
            food.calories = ifct.kj_to_kcal(kilojoules)
            self.corrections[code] = reason
        # 2. Rows that report zero energy while reporting macronutrients.  IFCT
        #    leaves the energy cell empty for the pure fats and oils group
        #    (T001-T014), which would otherwise make ghee and cooking oil look
        #    calorie-free.  Energy is filled in from the row's own macros using
        #    Atwater 4/4/9 - a rule, not a per-food guess.
        for code, food in self.ifct.items():
            if code in self.corrections or food.calories > 0:
                continue
            atwater = (
                max(0.0, food.carbs_g - food.fiber_g) * 4 + food.protein_g * 4 + food.fat_g * 9
            )
            if atwater >= 50:
                food.calories = atwater
                self.corrections[code] = (
                    f"energy was reported as zero; filled in as {atwater:.0f} kcal by "
                    "Atwater 4/4/9 from this row's own macronutrients"
                )

    def resolve_usda(self, alts: List[List[str]], exclude: Optional[List[str]] = None):
        for tokens in alts:
            matches = sr28.search(self.usda, tokens, exclude or [], limit=1)
            if matches:
                return matches[0]
        return None

    def resolve_ifct(self, code: str):
        return self.ifct.get(code)


def _round_nutrients(values: Dict[str, float]) -> Dict[str, float]:
    return {key: round(float(values[key]), 2) for key in NUTRIENT_KEYS}


def build_usda_rows(resolver: Resolver) -> List[dict]:
    rows = []
    for spec in USDA_SELECTION:
        food = resolver.resolve_usda(spec["alts"], spec.get("exc"))
        if food is None:
            resolver.unresolved.append(f"USDA: {spec['name']} (alts={spec['alts']})")
            continue
        rows.append(
            dict(
                external_id=f"usda-{food.ndb_no}",
                name=spec["name"],
                category=spec["category"],
                source="USDA SR28",
                source_ref=f"NDB {food.ndb_no} — {food.long_desc}",
                serving_description=spec["serving"],
                serving_size_g=round(float(spec["serving_g"]), 2),
                **_round_nutrients(food.per_100g),
            )
        )
    return rows


def build_ifct_rows(resolver: Resolver) -> List[dict]:
    rows = []
    for spec in IFCT_SELECTION:
        food = resolver.resolve_ifct(spec["code"])
        if food is None:
            resolver.unresolved.append(f"IFCT: {spec['name']} (code={spec['code']})")
            continue
        source_ref = f"{spec['code']} — {food.name}"
        if spec["code"] in resolver.corrections:
            source_ref += f" [{resolver.corrections[spec['code']]}]"
        rows.append(
            dict(
                external_id=f"ifct-{spec['code'].lower()}",
                name=spec["name"],
                category=spec["category"],
                source="IFCT 2017",
                source_ref=source_ref,
                serving_description=spec["serving"],
                serving_size_g=round(float(spec["serving_g"]), 2),
                **_round_nutrients(food.per_100g),
            )
        )
    return rows


def _ingredient_per_100g(resolver: Resolver, kind: str, ref) -> Tuple[Dict[str, float], str]:
    if kind == "ifct":
        food = resolver.resolve_ifct(ref)
        if food is None:
            raise BuildError(f"recipe ingredient not found: IFCT {ref}")
        return food.per_100g, f"IFCT {ref}"
    if kind == "usda":
        food = resolver.resolve_usda([ref])
        if food is None:
            raise BuildError(f"recipe ingredient not found: USDA {ref}")
        return food.per_100g, f"USDA {food.ndb_no}"
    raise BuildError(f"unknown ingredient source '{kind}'")


def build_recipe_rows(resolver: Resolver) -> List[dict]:
    rows = []
    for spec in RECIPES:
        totals = {key: 0.0 for key in NUTRIENT_KEYS}
        refs = []
        for kind, ref, grams in spec["ingredients"]:
            per_100g, label = _ingredient_per_100g(resolver, kind, ref)
            factor = float(grams) / 100.0
            for key in NUTRIENT_KEYS:
                totals[key] += per_100g[key] * factor
            refs.append(f"{label} x{grams:g}g")
        yield_g = float(spec["yield_g"])
        if yield_g <= 0:
            raise BuildError(f"recipe '{spec['name']}' has a non-positive yield")
        per_100g_dish = {key: totals[key] * 100.0 / yield_g for key in NUTRIENT_KEYS}
        rows.append(
            dict(
                external_id=f"recipe-{slugify(spec['name'])}",
                name=spec["name"],
                category=spec["category"],
                source="Recipe (IFCT 2017 / USDA SR28)",
                source_ref=f"yield {yield_g:g} g from " + ", ".join(refs),
                serving_description=spec["serving"],
                serving_size_g=round(float(spec["serving_g"]), 2),
                **_round_nutrients(per_100g_dish),
            )
        )
    return rows


def sanity_check(rows: List[dict]) -> List[str]:
    """Structural checks on the generated table.

    These guard the dataset itself, independent of the application's runtime
    validation, and are re-asserted by ``tests/unit/test_dataset_integrity.py``.
    """
    problems: List[str] = []
    seen_ids, seen_names = set(), set()
    for row in rows:
        name = row["name"]
        if row["external_id"] in seen_ids:
            problems.append(f"duplicate external_id: {row['external_id']}")
        if name.lower() in seen_names:
            problems.append(f"duplicate name: {name}")
        seen_ids.add(row["external_id"])
        seen_names.add(name.lower())

        for key in NUTRIENT_KEYS:
            if row[key] < 0:
                problems.append(f"{name}: negative {key} ({row[key]})")
        if row["serving_size_g"] <= 0:
            problems.append(f"{name}: serving_size_g must be positive")
        if row["carbs_g"] > 105 or row["protein_g"] > 105 or row["fat_g"] > 105:
            problems.append(f"{name}: macro per 100 g out of range")
        if row["calories"] > 950:
            problems.append(f"{name}: calories per 100 g out of range ({row['calories']})")
        if row["fiber_g"] > row["carbs_g"] + 0.5:
            problems.append(f"{name}: fibre ({row['fiber_g']}) exceeds carbohydrate ({row['carbs_g']})")
        if row["sugar_g"] > row["carbs_g"] + 0.5:
            problems.append(f"{name}: sugar ({row['sugar_g']}) exceeds carbohydrate ({row['carbs_g']})")

        # Atwater energy cross-check.  Both source tables derive energy from
        # *available* carbohydrate (total carbohydrate minus dietary fibre), so
        # the check must subtract fibre before applying 4/4/9 - otherwise every
        # high-fibre food looks wrong.  The tolerance stays wide because both
        # tables use food-specific Atwater and Jones factors rather than the
        # generic ones.
        if name in ENERGY_CHECK_EXEMPT_NAMES:
            continue
        available_carbs = max(0.0, row["carbs_g"] - row["fiber_g"])
        atwater = available_carbs * 4 + row["protein_g"] * 4 + row["fat_g"] * 9
        if row["calories"] >= 40 and atwater > 0:
            ratio = atwater / row["calories"]
            if ratio < 0.75 or ratio > 1.25:
                problems.append(
                    f"{name}: energy {row['calories']} kcal vs Atwater {atwater:.0f} kcal (ratio {ratio:.2f})"
                )
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Build GlucoTrack's local food database")
    parser.add_argument("--output", default=OUTPUT_FILE)
    parser.add_argument("--strict", action="store_true", help="fail on any sanity problem")
    args = parser.parse_args()

    resolver = Resolver()
    print(f"USDA SR28 records parsed: {len(resolver.usda)}")
    print(f"IFCT 2017 records parsed: {len(resolver.ifct)}")

    rows = build_usda_rows(resolver) + build_ifct_rows(resolver) + build_recipe_rows(resolver)
    rows.sort(key=lambda r: (r["category"], r["name"]))

    if resolver.unresolved:
        print("\nUNRESOLVED CURATION ENTRIES:")
        for item in resolver.unresolved:
            print("  -", item)

    problems = sanity_check(rows)
    if problems:
        print("\nSANITY PROBLEMS:")
        for item in problems:
            print("  -", item)

    with open(args.output, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    by_source: Dict[str, int] = {}
    for row in rows:
        by_source[row["source"]] = by_source.get(row["source"], 0) + 1
    print(f"\nWrote {len(rows)} foods to {args.output}")
    for source, count in sorted(by_source.items()):
        print(f"  {source}: {count}")

    if args.strict and (problems or resolver.unresolved):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
