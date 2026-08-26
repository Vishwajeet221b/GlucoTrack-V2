"""The Meal Balance Score - a deterministic, rule-based 0-100 score.

There is no machine learning here and no hidden state.  The score is five
independent components worth 20 points each, computed with published linear
ramps over per-100-kcal nutrient densities.  Normalising by energy is what makes
the score portion-independent: doubling a meal does not change its balance.

    component          measure                       full marks        zero marks
    ---------------------------------------------------------------------------
    Protein            g protein per 100 kcal        >= 5.0            0.0
    Fibre              g fibre per 100 kcal          >= 1.5            0.0
    Carbohydrate share % of energy from carbohydrate 40-55 (plateau)   <=15 or >=75
    Sugar restraint    g sugar per 100 kcal          <= 2.0            >= 10.0
    Sodium restraint   mg sodium per 100 kcal        <= 100            >= 500

Each component's points are rounded to one decimal and then summed, so the
component values a user sees always add up to the score they see.  The score
itself is the integer nearest that sum.

Rationale for the reference values, so the numbers are not arbitrary:
  * 5 g protein / 100 kcal corresponds to ~20% of energy from protein, the upper
    end of the commonly recommended 10-20% band.
  * 1.5 g fibre / 100 kcal corresponds to ~15 g fibre per 1000 kcal, aligned
    with the 14 g/1000 kcal dietary reference intake.
  * A 40-55% carbohydrate share sits inside the 45-65% acceptable macronutrient
    distribution range while rewarding the lower half of it, which is the point
    of a carbohydrate-aware tracker.
  * 2 g sugar / 100 kcal is ~8% of energy from sugar, just inside the WHO
    recommendation of under 10% of energy from free sugars.
  * 100 mg sodium / 100 kcal corresponds to ~2000 mg sodium for a 2000 kcal day,
    just inside the WHO recommendation of under 2000 mg per day.
"""

from __future__ import annotations

from typing import Dict, List, Mapping, Optional

from .constants import KCAL_PER_G_CARB, NUTRIENT_KEYS

COMPONENT_MAX_POINTS = 20.0
COMPONENT_COUNT = 5
MAX_SCORE = 100
MIN_SCORE = 0

# Energy floor.  Below this the densities become numerically meaningless (a
# single stick of celery would swing every ratio), so no score is produced.
MIN_SCORABLE_CALORIES = 20.0

PROTEIN_PER_100KCAL_FULL = 5.0
PROTEIN_PER_100KCAL_ZERO = 0.0

FIBER_PER_100KCAL_FULL = 1.5
FIBER_PER_100KCAL_ZERO = 0.0

CARB_SHARE_IDEAL_LOW = 40.0
CARB_SHARE_IDEAL_HIGH = 55.0
CARB_SHARE_ZERO_LOW = 15.0
CARB_SHARE_ZERO_HIGH = 75.0

SUGAR_PER_100KCAL_FULL = 2.0
SUGAR_PER_100KCAL_ZERO = 10.0

SODIUM_PER_100KCAL_FULL = 100.0
SODIUM_PER_100KCAL_ZERO = 500.0

GRADE_BANDS = (
    (85, "excellent", "Excellent"),
    (70, "good", "Good"),
    (55, "fair", "Fair"),
    (40, "limited", "Limited"),
    (0, "poor", "Poor"),
)

NO_DATA_GRADE = ("no_data", "Not enough data")


class ScoringError(ValueError):
    """Raised when the scorer is given something it cannot interpret."""


def _as_float(value, field: str) -> float:
    if isinstance(value, bool) or value is None:
        raise ScoringError(f"{field} must be a number")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ScoringError(f"{field} must be a number") from None
    if result != result or result in (float("inf"), float("-inf")):
        raise ScoringError(f"{field} must be a finite number")
    if result < 0:
        raise ScoringError(f"{field} must not be negative")
    return result


def ramp_up(value: float, zero_at: float, full_at: float) -> float:
    """Linear 0..1 ramp that rises from ``zero_at`` to ``full_at``."""
    if full_at <= zero_at:
        raise ScoringError("full_at must be greater than zero_at for a rising ramp")
    if value <= zero_at:
        return 0.0
    if value >= full_at:
        return 1.0
    return (value - zero_at) / (full_at - zero_at)


def ramp_down(value: float, full_at: float, zero_at: float) -> float:
    """Linear 1..0 ramp that falls from ``full_at`` to ``zero_at``."""
    if zero_at <= full_at:
        raise ScoringError("zero_at must be greater than full_at for a falling ramp")
    if value <= full_at:
        return 1.0
    if value >= zero_at:
        return 0.0
    return (zero_at - value) / (zero_at - full_at)


def plateau(value: float, zero_low: float, ideal_low: float, ideal_high: float, zero_high: float) -> float:
    """Trapezoidal 0..1 ramp: 1 across the ideal band, tapering to 0 outside."""
    if not zero_low < ideal_low <= ideal_high < zero_high:
        raise ScoringError("plateau bounds must satisfy zero_low < ideal_low <= ideal_high < zero_high")
    if ideal_low <= value <= ideal_high:
        return 1.0
    if value < ideal_low:
        return ramp_up(value, zero_low, ideal_low)
    return ramp_down(value, ideal_high, zero_high)


def per_100_kcal(amount: float, calories: float) -> float:
    """Nutrient amount per 100 kcal of the meal."""
    if calories <= 0:
        raise ScoringError("calories must be greater than zero")
    return amount / (calories / 100.0)


def grade_for(score: int) -> tuple:
    for threshold, key, label in GRADE_BANDS:
        if score >= threshold:
            return key, label
    return GRADE_BANDS[-1][1], GRADE_BANDS[-1][2]


def _component(key: str, label: str, fraction: float, value: float, unit: str, target: str, advice: str) -> Dict:
    points = round(fraction * COMPONENT_MAX_POINTS, 1)
    return {
        "key": key,
        "label": label,
        "points": points,
        "max_points": COMPONENT_MAX_POINTS,
        "percent": round(fraction * 100.0, 1),
        "value": round(value, 2),
        "unit": unit,
        "target": target,
        "advice": advice if fraction < 0.75 else "",
    }


def meal_balance_score(totals: Mapping[str, float]) -> Dict[str, object]:
    """Score a meal (or a whole day) from its nutrient totals.

    Returns a dictionary with ``score`` (``int`` or ``None``), a grade, and the
    full per-component breakdown so the UI can show *why* a meal scored what it
    scored.  ``score`` is ``None`` only when the meal carries too little energy
    to normalise against; ``scorable`` says which case you are in.
    """
    for key in ("calories", "carbs_g", "protein_g", "fat_g", "sugar_g", "fiber_g", "sodium_mg"):
        if key not in totals:
            raise ScoringError(f"missing nutrient '{key}'")

    calories = _as_float(totals["calories"], "calories")
    carbs = _as_float(totals["carbs_g"], "carbs_g")
    protein = _as_float(totals["protein_g"], "protein_g")
    fat = _as_float(totals["fat_g"], "fat_g")
    sugar = _as_float(totals["sugar_g"], "sugar_g")
    fiber = _as_float(totals["fiber_g"], "fiber_g")
    sodium = _as_float(totals["sodium_mg"], "sodium_mg")

    if calories < MIN_SCORABLE_CALORIES:
        return {
            "score": None,
            "scorable": False,
            "grade_key": NO_DATA_GRADE[0],
            "grade": NO_DATA_GRADE[1],
            "components": [],
            "reason": (
                f"A balance score needs at least {MIN_SCORABLE_CALORIES:g} kcal of food; "
                "this meal has less than that."
            ),
        }

    protein_density = per_100_kcal(protein, calories)
    fiber_density = per_100_kcal(fiber, calories)
    sugar_density = per_100_kcal(sugar, calories)
    sodium_density = per_100_kcal(sodium, calories)
    macro_kcal = carbs * KCAL_PER_G_CARB + protein * 4.0 + fat * 9.0
    carb_share = (carbs * KCAL_PER_G_CARB / macro_kcal * 100.0) if macro_kcal > 0 else 0.0

    components: List[Dict] = [
        _component(
            "protein",
            "Protein adequacy",
            ramp_up(protein_density, PROTEIN_PER_100KCAL_ZERO, PROTEIN_PER_100KCAL_FULL),
            protein_density,
            "g per 100 kcal",
            f"at least {PROTEIN_PER_100KCAL_FULL:g} g per 100 kcal",
            "Add a protein source such as dal, paneer, eggs, chicken or yoghurt.",
        ),
        _component(
            "fiber",
            "Fibre adequacy",
            ramp_up(fiber_density, FIBER_PER_100KCAL_ZERO, FIBER_PER_100KCAL_FULL),
            fiber_density,
            "g per 100 kcal",
            f"at least {FIBER_PER_100KCAL_FULL:g} g per 100 kcal",
            "Add vegetables, whole grains, or a pulse to raise fibre.",
        ),
        _component(
            "carb_share",
            "Carbohydrate share of energy",
            plateau(
                carb_share,
                CARB_SHARE_ZERO_LOW,
                CARB_SHARE_IDEAL_LOW,
                CARB_SHARE_IDEAL_HIGH,
                CARB_SHARE_ZERO_HIGH,
            ),
            carb_share,
            "% of energy",
            f"{CARB_SHARE_IDEAL_LOW:g}-{CARB_SHARE_IDEAL_HIGH:g}% of energy",
            "Rebalance the plate: this meal leans heavily one way on carbohydrate.",
        ),
        _component(
            "sugar",
            "Sugar restraint",
            ramp_down(sugar_density, SUGAR_PER_100KCAL_FULL, SUGAR_PER_100KCAL_ZERO),
            sugar_density,
            "g per 100 kcal",
            f"at most {SUGAR_PER_100KCAL_FULL:g} g per 100 kcal",
            "Cut back on sugary items, juices or sweets in this meal.",
        ),
        _component(
            "sodium",
            "Sodium restraint",
            ramp_down(sodium_density, SODIUM_PER_100KCAL_FULL, SODIUM_PER_100KCAL_ZERO),
            sodium_density,
            "mg per 100 kcal",
            f"at most {SODIUM_PER_100KCAL_FULL:g} mg per 100 kcal",
            "Use less salt, or fewer salted and processed items.",
        ),
    ]

    total_points = sum(component["points"] for component in components)
    score = int(round(min(float(MAX_SCORE), max(float(MIN_SCORE), total_points))))
    grade_key, grade_label = grade_for(score)
    weakest = min(components, key=lambda component: component["points"])
    return {
        "score": score,
        "scorable": True,
        "grade_key": grade_key,
        "grade": grade_label,
        "components": components,
        "reason": "",
        "weakest_component": weakest["key"],
        "suggestion": (
            f"Weakest area is {weakest['label'].lower()}. {weakest['advice']}"
            if weakest["advice"]
            else "Well balanced across all five checks."
        ),
    }


def score_or_none(totals: Optional[Mapping[str, float]]) -> Optional[int]:
    """Convenience wrapper returning just the integer score, or ``None``."""
    if not totals:
        return None
    missing = [key for key in NUTRIENT_KEYS if key not in totals]
    if missing:
        return None
    return meal_balance_score(totals)["score"]
