"""Integrity tests for the shipped food database.

These treat ``data/foods.csv`` as a deliverable in its own right.  Data defects
are a real category of defect: a wrong number here silently corrupts every
calculation downstream, and no amount of testing the arithmetic would catch it.
"""

from __future__ import annotations

import csv
import os

import pytest

from app.core.constants import FOOD_CATEGORIES, NUTRIENT_KEYS
from app.core.scoring import meal_balance_score

pytestmark = pytest.mark.unit

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FOODS_CSV = os.path.join(ROOT, "data", "foods.csv")

REQUIRED_COLUMNS = {
    "external_id",
    "name",
    "category",
    "source",
    "source_ref",
    "serving_description",
    "serving_size_g",
    *NUTRIENT_KEYS,
}

# Foods every build must contain: the demo data and several tests refer to them
# by name, so losing one is a regression rather than a curation choice.
REQUIRED_FOODS = (
    "Chapati / roti (whole wheat)",
    "Rice, cooked, plain",
    "Dal tadka (toor dal)",
    "Idli, steamed",
    "Dosa, plain",
    "Paneer",
    "Banana, raw",
    "Egg, whole, hard-boiled",
    "Milk, cow, whole",
    "Almonds",
    "Salt, table",
    "Ghee",
)


@pytest.fixture(scope="module")
def rows():
    assert os.path.exists(FOODS_CSV), (
        f"{FOODS_CSV} is missing. Run 'python data/build_dataset.py' to generate it."
    )
    with open(FOODS_CSV, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture(scope="module")
def numeric_rows(rows):
    parsed = []
    for row in rows:
        record = dict(row)
        for key in list(NUTRIENT_KEYS) + ["serving_size_g"]:
            record[key] = float(row[key])
        parsed.append(record)
    return parsed


class TestStructure:
    def test_the_file_has_every_required_column(self, rows):
        assert REQUIRED_COLUMNS <= set(rows[0].keys())

    def test_the_library_is_a_useful_size(self, rows):
        assert len(rows) >= 200, f"only {len(rows)} foods"

    def test_external_ids_are_unique(self, rows):
        ids = [row["external_id"] for row in rows]
        assert len(ids) == len(set(ids))

    def test_names_are_unique_case_insensitively(self, rows):
        names = [row["name"].strip().lower() for row in rows]
        duplicates = {name for name in names if names.count(name) > 1}
        assert not duplicates, duplicates

    def test_no_blank_names_or_ids(self, rows):
        for row in rows:
            assert row["name"].strip()
            assert row["external_id"].strip()

    def test_every_category_is_a_known_category(self, rows):
        unknown = {row["category"] for row in rows} - set(FOOD_CATEGORIES)
        assert not unknown, unknown

    def test_every_food_records_its_source(self, rows):
        for row in rows:
            assert row["source"].strip()
            assert row["source_ref"].strip(), row["name"]

    def test_sources_are_the_expected_three(self, rows):
        assert {row["source"] for row in rows} == {
            "USDA SR28",
            "IFCT 2017",
            "Recipe (IFCT 2017 / USDA SR28)",
        }

    def test_serving_descriptions_are_present(self, rows):
        for row in rows:
            assert row["serving_description"].strip(), row["name"]


class TestCoverage:
    @pytest.mark.parametrize("name", REQUIRED_FOODS)
    def test_required_food_is_present(self, rows, name):
        assert any(row["name"] == name for row in rows), name

    def test_indian_foods_are_well_represented(self, rows):
        indian = [row for row in rows if row["source"] != "USDA SR28"]
        assert len(indian) >= 100, f"only {len(indian)} Indian-source foods"

    def test_indian_prepared_dishes_are_present(self, rows):
        dishes = [row for row in rows if row["category"] == "Indian Dishes"]
        assert len(dishes) >= 30, f"only {len(dishes)} Indian dishes"

    def test_most_categories_have_several_foods(self, rows):
        counts = {}
        for row in rows:
            counts[row["category"]] = counts.get(row["category"], 0) + 1
        thin = {category: count for category, count in counts.items() if count < 3}
        assert not thin, thin


class TestNumericSanity:
    def test_no_negative_values(self, numeric_rows):
        for row in numeric_rows:
            for key in NUTRIENT_KEYS:
                assert row[key] >= 0, f"{row['name']}: {key}={row[key]}"

    def test_serving_sizes_are_plausible(self, numeric_rows):
        for row in numeric_rows:
            assert 0 < row["serving_size_g"] <= 2000, f"{row['name']}: {row['serving_size_g']} g"

    @pytest.mark.boundary
    def test_macros_stay_within_one_hundred_grams_per_hundred_grams(self, numeric_rows):
        for row in numeric_rows:
            for key in ("carbs_g", "protein_g", "fat_g", "sugar_g", "fiber_g"):
                assert row[key] <= 100.5, f"{row['name']}: {key}={row[key]}"

    @pytest.mark.boundary
    def test_energy_density_is_plausible(self, numeric_rows):
        # Pure fat is 900 kcal per 100 g, so nothing can exceed that.
        for row in numeric_rows:
            assert row["calories"] <= 900.5, f"{row['name']}: {row['calories']} kcal"

    def test_sugar_never_exceeds_carbohydrate(self, numeric_rows):
        for row in numeric_rows:
            assert row["sugar_g"] <= row["carbs_g"] + 0.5, (
                f"{row['name']}: sugar {row['sugar_g']} > carbs {row['carbs_g']}"
            )

    def test_fibre_never_exceeds_carbohydrate(self, numeric_rows):
        for row in numeric_rows:
            assert row["fiber_g"] <= row["carbs_g"] + 0.5, (
                f"{row['name']}: fibre {row['fiber_g']} > carbs {row['carbs_g']}"
            )

    def test_energy_agrees_with_the_macronutrients(self, numeric_rows):
        """Atwater cross-check on available carbohydrate, protein and fat.

        Both source tables derive energy from carbohydrate *excluding* fibre, so
        fibre is subtracted before applying 4/4/9.  The tolerance is wide because
        the sources use food-specific factors.
        """
        exempt = {"Beer, regular"}
        problems = []
        for row in numeric_rows:
            if row["name"] in exempt or row["calories"] < 40:
                continue
            available = max(0.0, row["carbs_g"] - row["fiber_g"])
            atwater = available * 4 + row["protein_g"] * 4 + row["fat_g"] * 9
            if atwater <= 0:
                continue
            ratio = atwater / row["calories"]
            if ratio < 0.75 or ratio > 1.25:
                problems.append(f"{row['name']}: {row['calories']} kcal vs Atwater {atwater:.0f}")
        assert not problems, problems

    def test_no_food_is_entirely_zero(self, numeric_rows):
        # Table salt is legitimately zero-energy but carries sodium, so the check
        # is that *something* is non-zero.
        for row in numeric_rows:
            assert any(row[key] > 0 for key in NUTRIENT_KEYS), row["name"]


class TestKnownValues:
    """Spot checks against published reference values.

    If a future dataset rebuild silently changes a well-known food, this fails.
    """

    @pytest.mark.parametrize(
        "name,key,expected,tolerance",
        [
            ("Banana, raw", "calories", 89.0, 1.0),
            ("Banana, raw", "carbs_g", 22.8, 0.5),
            ("Apple, raw, with skin", "calories", 52.0, 1.0),
            ("Almonds", "calories", 579.0, 2.0),
            ("Almonds", "fat_g", 49.9, 0.5),
            ("Olive oil", "fat_g", 100.0, 0.5),
            ("Sugar, granulated (white)", "carbs_g", 100.0, 0.5),
            ("Salt, table", "sodium_mg", 38758.0, 10.0),
            ("Chicken breast, roasted, skinless", "protein_g", 31.0, 0.5),
            ("Rice, white, raw (milled)", "calories", 356.4, 1.0),
            ("Atta (whole wheat flour)", "fiber_g", 11.4, 0.5),
            ("Ghee", "fat_g", 100.0, 0.5),
            ("Paneer", "protein_g", 18.9, 0.5),
        ],
    )
    def test_reference_value(self, numeric_rows, name, key, expected, tolerance):
        row = next((item for item in numeric_rows if item["name"] == name), None)
        assert row is not None, f"{name} is missing from the dataset"
        assert row[key] == pytest.approx(expected, abs=tolerance)

    def test_ghee_and_oils_are_not_calorie_free(self, numeric_rows):
        # IFCT leaves the energy cell empty for pure fats; the build fills it in
        # from the macronutrients. This guards that correction.
        for name in ("Ghee", "Mustard oil", "Groundnut oil"):
            row = next((item for item in numeric_rows if item["name"] == name), None)
            assert row is not None, name
            assert row["calories"] > 800, f"{name}: {row['calories']} kcal"

    def test_ifct_sodium_is_in_milligrams(self, numeric_rows):
        # Cow milk is about 25 mg sodium per 100 g. If the gram-to-milligram
        # conversion were dropped this would read 0.025.
        milk = next(item for item in numeric_rows if item["name"] == "Milk, cow, whole")
        assert 10 <= milk["sodium_mg"] <= 60, milk["sodium_mg"]


class TestEveryFoodIsUsable:
    def test_every_food_can_be_scored_or_is_explicitly_unscorable(self, numeric_rows):
        for row in numeric_rows:
            totals = {key: row[key] for key in NUTRIENT_KEYS}
            result = meal_balance_score(totals)
            if result["scorable"]:
                assert 0 <= result["score"] <= 100, row["name"]
            else:
                assert row["calories"] < 20, row["name"]

    def test_a_single_serving_of_every_food_is_a_plausible_portion(self, numeric_rows):
        for row in numeric_rows:
            grams = row["serving_size_g"]
            calories = row["calories"] * grams / 100.0
            assert calories <= 1800, f"{row['name']}: one serving is {calories:.0f} kcal"
