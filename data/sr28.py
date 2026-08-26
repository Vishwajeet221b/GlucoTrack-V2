"""Reader for the USDA National Nutrient Database for Standard Reference, Release 28.

The two source files (``ABBREV.txt`` and ``FOOD_DES.txt``) ship with this
repository under ``data/sources/``.  They use the classic USDA flat-file
format: fields separated by ``^`` with text fields wrapped in ``~``.

Only the nutrients GlucoTrack actually tracks are extracted.  Everything is
already expressed per 100 g of edible portion in the source data, which is the
canonical basis used throughout the application.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

SOURCES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sources")
ABBREV_FILE = os.path.join(SOURCES_DIR, "usda_sr28_ABBREV.txt")
FOOD_DES_FILE = os.path.join(SOURCES_DIR, "usda_sr28_FOOD_DES.txt")

# Zero-based column indexes in ABBREV.txt (USDA SR28 documentation, Table 12).
COL_NDB_NO = 0
COL_SHRT_DESC = 1
COL_ENERG_KCAL = 3
COL_PROTEIN = 4
COL_LIPID_TOT = 5
COL_CARBOHYDRT = 7
COL_FIBER_TD = 8
COL_SUGAR_TOT = 9
COL_SODIUM = 15
COL_GMWT_1 = 48
COL_GMWT_DESC1 = 49
COL_GMWT_2 = 50
COL_GMWT_DESC2 = 51

# Zero-based column indexes in FOOD_DES.txt.
COL_DES_NDB_NO = 0
COL_DES_FDGRP_CD = 1
COL_DES_LONG_DESC = 2


@dataclass
class Sr28Food:
    ndb_no: str
    short_desc: str
    long_desc: str
    food_group: str
    calories: float
    protein_g: float
    fat_g: float
    carbs_g: float
    fiber_g: float
    sugar_g: float
    sodium_mg: float
    household_measures: List[tuple] = field(default_factory=list)
    imputed: List[str] = field(default_factory=list)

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


def _unquote(value: str) -> str:
    value = value.strip()
    if value.startswith("~") and value.endswith("~"):
        value = value[1:-1]
    return value.strip()


def _number(value: str, default: Optional[float] = None) -> Optional[float]:
    value = _unquote(value)
    if value == "":
        return default
    try:
        return float(value)
    except ValueError:
        return default


def load_descriptions(path: str = FOOD_DES_FILE) -> Dict[str, tuple]:
    """Return ``{ndb_no: (food_group_code, long_description)}``."""
    out: Dict[str, tuple] = {}
    with open(path, "r", encoding="latin-1") as handle:
        for line in handle:
            if not line.strip():
                continue
            parts = line.rstrip("\r\n").split("^")
            if len(parts) <= COL_DES_LONG_DESC:
                continue
            ndb = _unquote(parts[COL_DES_NDB_NO])
            out[ndb] = (
                _unquote(parts[COL_DES_FDGRP_CD]),
                _unquote(parts[COL_DES_LONG_DESC]),
            )
    return out


def load_foods(
    abbrev_path: str = ABBREV_FILE, food_des_path: str = FOOD_DES_FILE
) -> Dict[str, Sr28Food]:
    """Parse SR28 into ``{ndb_no: Sr28Food}``.

    A row is only published when the five *core* values are present: energy,
    protein, fat, total carbohydrate and sodium.  SR28 frequently leaves
    ``Fiber_TD`` and ``Sugar_Tot`` blank for foods where the nutrient was never
    analysed because it is known to be negligible (meat, fish, eggs, pure fats).
    Those two are therefore imputed as ``0.0`` and the imputation is recorded on
    the record so it can be surfaced in the dataset provenance.
    """
    descriptions = load_descriptions(food_des_path)
    foods: Dict[str, Sr28Food] = {}
    with open(abbrev_path, "r", encoding="latin-1") as handle:
        for line in handle:
            if not line.strip():
                continue
            parts = line.rstrip("\r\n").split("^")
            if len(parts) <= COL_GMWT_DESC2:
                continue
            ndb = _unquote(parts[COL_NDB_NO])
            core = {
                "calories": _number(parts[COL_ENERG_KCAL]),
                "protein_g": _number(parts[COL_PROTEIN]),
                "fat_g": _number(parts[COL_LIPID_TOT]),
                "carbs_g": _number(parts[COL_CARBOHYDRT]),
                "sodium_mg": _number(parts[COL_SODIUM]),
            }
            if any(v is None for v in core.values()):
                continue
            imputed = []
            fiber = _number(parts[COL_FIBER_TD])
            if fiber is None:
                fiber, _ = 0.0, imputed.append("fiber_g")
            sugar = _number(parts[COL_SUGAR_TOT])
            if sugar is None:
                sugar, _ = 0.0, imputed.append("sugar_g")
            values = dict(core, fiber_g=fiber, sugar_g=sugar)
            measures = []
            for weight_idx, desc_idx in ((COL_GMWT_1, COL_GMWT_DESC1), (COL_GMWT_2, COL_GMWT_DESC2)):
                grams = _number(parts[weight_idx])
                desc = _unquote(parts[desc_idx])
                if grams and desc:
                    measures.append((desc, grams))
            group_code, long_desc = descriptions.get(ndb, ("", ""))
            foods[ndb] = Sr28Food(
                ndb_no=ndb,
                short_desc=_unquote(parts[COL_SHRT_DESC]),
                long_desc=long_desc or _unquote(parts[COL_SHRT_DESC]),
                food_group=group_code,
                household_measures=measures,
                imputed=imputed,
                **values,
            )
    return foods


def search(
    foods: Dict[str, Sr28Food],
    include: List[str],
    exclude: Optional[List[str]] = None,
    limit: int = 5,
) -> List[Sr28Food]:
    """Deterministic substring search over the SR28 long descriptions.

    ``include`` tokens must all be present, ``exclude`` tokens must all be
    absent.  Matches are ranked by description length (the plainest form of a
    food nearly always has the shortest description) and then by NDB number so
    the result never depends on dictionary ordering.
    """
    exclude = exclude or []
    inc = [t.upper() for t in include]
    exc = [t.upper() for t in exclude]
    matches = []
    for food in foods.values():
        desc = food.long_desc.upper()
        if all(token in desc for token in inc) and not any(token in desc for token in exc):
            matches.append(food)
    matches.sort(key=lambda f: (len(f.long_desc), f.ndb_no))
    return matches[:limit]
