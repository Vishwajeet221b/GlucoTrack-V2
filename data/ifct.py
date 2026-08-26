"""Reader for the Indian Food Composition Tables 2017 (IFCT 2017).

The source CSV shipped under ``data/sources/`` is the machine-readable release
of IFCT 2017 published by the National Institute of Nutrition (Hyderabad),
redistributed under the MIT licence by the ``@ifct2017/compositions`` project.

Two normalisations happen here so that IFCT rows are directly comparable with
USDA rows:

1. **Energy** is published in kilojoules; it is converted to kilocalories using
   the exact factor 4.184 kJ per kcal.
2. **Carbohydrate** is published as *available* carbohydrate (``choavldf``),
   which excludes dietary fibre.  USDA and nutrition labels report *total*
   carbohydrate, so dietary fibre is added back here.
3. **Minerals** are published in grams per 100 g in this release, so sodium is
   multiplied by 1000 to reach the milligrams GlucoTrack tracks.  Verified
   against published IFCT 2017 figures: cow milk calcium 0.118 -> 118 mg,
   sesame seed calcium 1.283 -> 1283 mg, prawns sodium 0.849 -> 849 mg.
"""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from typing import Dict, Optional

SOURCES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sources")
IFCT_FILE = os.path.join(SOURCES_DIR, "ifct2017_compositions.csv")

KJ_PER_KCAL = 4.184
# This IFCT release reports minerals in grams per 100 g.
MINERAL_G_TO_MG = 1000.0

COL_CODE = "Food Code; code"
COL_NAME = "Food Name; name"
COL_GROUP = "Food Group; grup"
COL_ENERGY_KJ = "Energy; enerc"
COL_PROTEIN = "Protein; protcnt"
COL_FAT = "Total Fat; fatce"
COL_FIBER = "Dietary Fiber; fibtg"
COL_CARB_AVAIL = "Carbohydrate; choavldf"
COL_FREE_SUGAR = "Free Sugars; fsugar"
COL_SODIUM = "Sodium (Na); na"


@dataclass
class IfctFood:
    code: str
    name: str
    food_group: str
    calories: float
    protein_g: float
    fat_g: float
    carbs_g: float
    fiber_g: float
    sugar_g: float
    sodium_mg: float

    @property
    def per_100g(self) -> Dict[str, float]:
        return {
            "calories": self.calories,
            "carbs_g": self.carbs_g,
            "protein_g": self.protein_g,
            "fat_g": self.fat_g,
            "sugar_g": self.sugar_g,
            "fiber_g": self.fiber_g,
            "sodium_mg": self.sodium_mg,
        }


def _number(value: Optional[str], default: Optional[float] = None) -> Optional[float]:
    if value is None:
        return default
    value = value.strip()
    if value == "" or value.lower() in {"na", "-", "nd"}:
        return default
    try:
        return float(value)
    except ValueError:
        return default


def kj_to_kcal(kilojoules: float) -> float:
    """Convert kilojoules to kilocalories (exact SI factor)."""
    return kilojoules / KJ_PER_KCAL


def load_foods(path: str = IFCT_FILE) -> Dict[str, IfctFood]:
    """Parse IFCT 2017 into ``{food_code: IfctFood}``."""
    foods: Dict[str, IfctFood] = {}
    with open(path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            code = (row.get(COL_CODE) or "").strip()
            if not code:
                continue
            energy_kj = _number(row.get(COL_ENERGY_KJ))
            protein = _number(row.get(COL_PROTEIN))
            fat = _number(row.get(COL_FAT))
            fiber = _number(row.get(COL_FIBER), 0.0)
            carb_avail = _number(row.get(COL_CARB_AVAIL))
            if None in (energy_kj, protein, fat, carb_avail):
                # Incomplete macro data: never publish a partially known food.
                continue
            foods[code] = IfctFood(
                code=code,
                name=(row.get(COL_NAME) or "").strip(),
                food_group=(row.get(COL_GROUP) or "").strip(),
                calories=kj_to_kcal(energy_kj),
                protein_g=protein,
                fat_g=fat,
                fiber_g=fiber or 0.0,
                # Normalise to total carbohydrate (label convention).
                carbs_g=carb_avail + (fiber or 0.0),
                sugar_g=_number(row.get(COL_FREE_SUGAR), 0.0) or 0.0,
                sodium_mg=(_number(row.get(COL_SODIUM), 0.0) or 0.0) * MINERAL_G_TO_MG,
            )
    return foods
