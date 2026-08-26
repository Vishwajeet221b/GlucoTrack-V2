"""Unit tests for the dataset build readers.

``data/`` is a build-time tool rather than part of the running application, but
it is still project code that produces the shipped food database, so the parsing
and unit conversions it performs are tested directly.
"""

from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.path.join(ROOT, "data")
if DATA_DIR not in sys.path:
    sys.path.insert(0, DATA_DIR)

pytestmark = pytest.mark.unit

sr28 = pytest.importorskip("sr28", reason="data build tools not on the path")
ifct = pytest.importorskip("ifct", reason="data build tools not on the path")


@pytest.fixture(scope="module")
def usda():
    if not os.path.exists(sr28.ABBREV_FILE):
        pytest.skip("USDA source files are not present")
    return sr28.load_foods()


@pytest.fixture(scope="module")
def indian():
    if not os.path.exists(ifct.IFCT_FILE):
        pytest.skip("IFCT source file is not present")
    return ifct.load_foods()


class TestUsdaReader:
    def test_a_useful_number_of_records_is_parsed(self, usda):
        assert len(usda) > 8000

    def test_records_are_keyed_by_ndb_number(self, usda):
        assert "09040" in usda  # bananas, raw
        assert usda["09040"].long_desc.lower().startswith("bananas")

    def test_known_values_match_the_published_table(self, usda):
        banana = usda["09040"]
        assert banana.calories == pytest.approx(89.0, abs=0.5)
        assert banana.carbs_g == pytest.approx(22.84, abs=0.1)
        assert banana.protein_g == pytest.approx(1.09, abs=0.05)

    def test_every_record_exposes_all_seven_nutrients(self, usda):
        sample = usda["09040"].per_100g
        assert set(sample) == {
            "calories", "carbs_g", "protein_g", "fat_g", "sugar_g", "fiber_g", "sodium_mg"
        }

    def test_household_measures_are_captured(self, usda):
        assert usda["09040"].household_measures

    def test_missing_fibre_or_sugar_is_imputed_and_recorded(self, usda):
        imputed = [food for food in usda.values() if food.imputed]
        assert imputed, "expected at least one row with an imputed nutrient"
        for food in imputed[:20]:
            for key in food.imputed:
                assert getattr(food, key) == 0.0

    def test_search_finds_an_exact_description(self, usda):
        matches = sr28.search(usda, ["Bananas, raw"])
        assert matches
        assert matches[0].ndb_no == "09040"

    def test_search_respects_exclusions(self, usda):
        with_dried = sr28.search(usda, ["Bananas"], limit=50)
        without = sr28.search(usda, ["Bananas"], ["dehydrated", "dried"], limit=50)
        assert len(without) <= len(with_dried)
        assert all("dried" not in food.long_desc.lower() for food in without)

    def test_search_is_deterministic(self, usda):
        first = [food.ndb_no for food in sr28.search(usda, ["Rice, brown"], limit=5)]
        for _ in range(5):
            assert [food.ndb_no for food in sr28.search(usda, ["Rice, brown"], limit=5)] == first

    def test_search_with_no_matches_returns_an_empty_list(self, usda):
        assert sr28.search(usda, ["definitely not a food description"]) == []


class TestIfctReader:
    def test_the_whole_table_is_parsed(self, indian):
        assert len(indian) > 500

    def test_records_are_keyed_by_food_code(self, indian):
        assert "A015" in indian  # rice, raw, milled
        assert "milled" in indian["A015"].name.lower()

    def test_energy_is_converted_from_kilojoules(self, indian):
        # IFCT publishes 1491 kJ for milled rice, which is 356.4 kcal.
        assert indian["A015"].calories == pytest.approx(356.4, abs=0.5)

    def test_kj_to_kcal_uses_the_si_factor(self):
        assert ifct.kj_to_kcal(4184.0) == pytest.approx(1000.0)
        assert ifct.kj_to_kcal(0) == 0

    def test_carbohydrate_is_normalised_to_include_fibre(self, indian):
        rice = indian["A015"]
        # IFCT: available carbohydrate 78.24 g, fibre 2.81 g -> 81.05 g total.
        assert rice.carbs_g == pytest.approx(81.05, abs=0.05)
        assert rice.carbs_g > rice.fiber_g

    def test_sodium_is_converted_to_milligrams(self, indian):
        # Cow milk is about 25 mg sodium per 100 g in IFCT.
        assert indian["L002"].sodium_mg == pytest.approx(25.5, abs=1.0)

    def test_calcium_style_magnitudes_confirm_the_unit_conversion(self, indian):
        # Sesame seed is famously calcium-rich; sodium must not be in that range.
        assert indian["H011"].sodium_mg < 100

    def test_every_record_exposes_all_seven_nutrients(self, indian):
        assert set(indian["A015"].per_100g) == {
            "calories", "carbs_g", "protein_g", "fat_g", "sugar_g", "fiber_g", "sodium_mg"
        }

    def test_rows_with_incomplete_macros_are_skipped(self, indian):
        for food in indian.values():
            assert food.protein_g is not None
            assert food.fat_g is not None
            assert food.carbs_g is not None


class TestBuildHelpers:
    def test_slugify_produces_stable_identifiers(self):
        build = pytest.importorskip("build_dataset")
        assert build.slugify("Chapati / roti (whole wheat)") == "chapati-roti-whole-wheat"
        assert build.slugify("Dal  tadka!!") == "dal-tadka"
        assert build.slugify("Café au lait") == "cafe-au-lait"

    def test_slugify_is_idempotent(self):
        build = pytest.importorskip("build_dataset")
        once = build.slugify("Rice, cooked, plain")
        assert build.slugify(once) == once

    def test_the_sanity_check_catches_impossible_rows(self):
        build = pytest.importorskip("build_dataset")
        row = {
            "external_id": "test-1", "name": "Impossible", "category": "Other",
            "source": "test", "source_ref": "", "serving_description": "1",
            "serving_size_g": 100.0, "calories": 100.0, "carbs_g": 10.0,
            "protein_g": 5.0, "fat_g": 2.0, "sugar_g": 50.0, "fiber_g": 1.0,
            "sodium_mg": 10.0,
        }
        problems = build.sanity_check([row])
        assert any("sugar" in problem for problem in problems)

    def test_the_sanity_check_passes_a_good_row(self):
        build = pytest.importorskip("build_dataset")
        row = {
            "external_id": "test-2", "name": "Fine", "category": "Other",
            "source": "test", "source_ref": "", "serving_description": "1",
            "serving_size_g": 100.0, "calories": 100.0, "carbs_g": 20.0,
            "protein_g": 3.0, "fat_g": 0.5, "sugar_g": 5.0, "fiber_g": 2.0,
            "sodium_mg": 10.0,
        }
        assert build.sanity_check([row]) == []

    def test_the_sanity_check_catches_duplicates(self):
        build = pytest.importorskip("build_dataset")
        row = {
            "external_id": "test-3", "name": "Twice", "category": "Other",
            "source": "test", "source_ref": "", "serving_description": "1",
            "serving_size_g": 100.0, "calories": 100.0, "carbs_g": 20.0,
            "protein_g": 3.0, "fat_g": 0.5, "sugar_g": 5.0, "fiber_g": 2.0,
            "sodium_mg": 10.0,
        }
        problems = build.sanity_check([row, dict(row)])
        assert any("duplicate" in problem for problem in problems)
