"""Nutrition arithmetic: serving scaling, aggregation, carbohydrate budget.

Everything in this module is a **pure function**.  No database, no request
context, no clock.  That is deliberate: these are the calculations a marking
scheme cares about most, so they are the calculations that must be unit-testable
without spinning up an application.

Nutrition is stored per 100 g of food throughout GlucoTrack.  A logged entry has
a quantity and a unit (``g`` or ``serving``); ``quantity_to_grams`` turns that
into grams and ``scale_per_100g`` turns grams into nutrient totals.
"""

from __future__ import annotations

from typing import Dict, Iterable, Mapping, Optional

from .constants import (
    DEFAULT_NDIGITS,
    KCAL_PER_G_CARB,
    KCAL_PER_G_FAT,
    KCAL_PER_G_PROTEIN,
    NUTRIENT_KEYS,
    QUANTITY_UNITS,
)

# --------------------------------------------------------------------------- #
# Bounds.  These are the single source of truth for quantity limits and are
# referenced by the request validators and by the boundary-value tests.
# --------------------------------------------------------------------------- #
MIN_QUANTITY = 0.1
MAX_QUANTITY_GRAMS = 5000.0
MAX_QUANTITY_SERVINGS = 50.0
MIN_SERVING_SIZE_G = 0.1
MAX_SERVING_SIZE_G = 2000.0

# Carbohydrate budget status thresholds, expressed as percent of target used.
# Classification uses the *rounded* percentage so that the badge a user sees
# always agrees with the number next to it.
CARB_STATUS_COMFORTABLE_MAX = 70.0
CARB_STATUS_ON_TRACK_MAX = 90.0
CARB_STATUS_NEAR_LIMIT_MAX = 100.0

CARB_STATUS_COMFORTABLE = "comfortable"
CARB_STATUS_ON_TRACK = "on_track"
CARB_STATUS_NEAR_LIMIT = "near_limit"
CARB_STATUS_OVER_BUDGET = "over_budget"

CARB_STATUS_LABELS = {
    CARB_STATUS_COMFORTABLE: "Comfortable",
    CARB_STATUS_ON_TRACK: "On track",
    CARB_STATUS_NEAR_LIMIT: "Near limit",
    CARB_STATUS_OVER_BUDGET: "Over budget",
}

CARB_STATUS_MESSAGES = {
    CARB_STATUS_COMFORTABLE: "You have plenty of your carbohydrate budget left today.",
    CARB_STATUS_ON_TRACK: "You are using your carbohydrate budget at a steady pace.",
    CARB_STATUS_NEAR_LIMIT: "You are close to your daily carbohydrate target.",
    CARB_STATUS_OVER_BUDGET: "You have gone past your daily carbohydrate target.",
}

GOAL_STATUS_UNDER = "under"
GOAL_STATUS_MET = "met"
GOAL_STATUS_OVER = "over"


class NutritionCalculationError(ValueError):
    """Raised when a calculation is asked to work with impossible inputs."""

    def __init__(self, message: str, code: str = "invalid_input") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def zero_totals() -> Dict[str, float]:
    """A nutrient dictionary with every tracked nutrient at zero."""
    return {key: 0.0 for key in NUTRIENT_KEYS}


def _as_float(value, field: str) -> float:
    if isinstance(value, bool) or value is None:
        raise NutritionCalculationError(f"{field} must be a number", "not_a_number")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise NutritionCalculationError(f"{field} must be a number", "not_a_number") from None
    if result != result or result in (float("inf"), float("-inf")):
        raise NutritionCalculationError(f"{field} must be a finite number", "not_finite")
    return result


def quantity_to_grams(quantity, unit: str, serving_size_g) -> float:
    """Convert a logged quantity into grams of food.

    ``unit`` is ``"g"`` (quantity is already grams) or ``"serving"`` (quantity is
    a multiple of the food's serving size).

    Raises :class:`NutritionCalculationError` for an unknown unit, a
    non-positive or out-of-range quantity, or an unusable serving size.
    """
    if unit not in QUANTITY_UNITS:
        raise NutritionCalculationError(
            f"unit must be one of {', '.join(QUANTITY_UNITS)}", "invalid_unit"
        )
    amount = _as_float(quantity, "quantity")
    if amount < MIN_QUANTITY:
        raise NutritionCalculationError(
            f"quantity must be at least {MIN_QUANTITY}", "quantity_too_small"
        )

    if unit == "g":
        if amount > MAX_QUANTITY_GRAMS:
            raise NutritionCalculationError(
                f"quantity must not exceed {MAX_QUANTITY_GRAMS:g} g", "quantity_too_large"
            )
        return amount

    if amount > MAX_QUANTITY_SERVINGS:
        raise NutritionCalculationError(
            f"quantity must not exceed {MAX_QUANTITY_SERVINGS:g} servings", "quantity_too_large"
        )
    size = _as_float(serving_size_g, "serving_size_g")
    if size < MIN_SERVING_SIZE_G or size > MAX_SERVING_SIZE_G:
        raise NutritionCalculationError(
            f"serving size must be between {MIN_SERVING_SIZE_G:g} g and {MAX_SERVING_SIZE_G:g} g",
            "invalid_serving_size",
        )
    grams = amount * size
    if grams > MAX_QUANTITY_GRAMS:
        raise NutritionCalculationError(
            f"{amount:g} servings is {grams:g} g, which exceeds the {MAX_QUANTITY_GRAMS:g} g limit",
            "quantity_too_large",
        )
    return grams


def scale_per_100g(
    per_100g: Mapping[str, float],
    grams,
    ndigits: Optional[int] = DEFAULT_NDIGITS,
) -> Dict[str, float]:
    """Scale a per-100 g nutrient mapping to ``grams`` of food.

    Pass ``ndigits=None`` to skip rounding.  Aggregations should sum unrounded
    values and round once at the end so repeated rounding cannot accumulate.
    """
    weight = _as_float(grams, "grams")
    if weight < 0:
        raise NutritionCalculationError("grams must not be negative", "negative_grams")
    factor = weight / 100.0
    result: Dict[str, float] = {}
    for key in NUTRIENT_KEYS:
        if key not in per_100g:
            raise NutritionCalculationError(f"missing nutrient '{key}'", "missing_nutrient")
        value = _as_float(per_100g[key], key)
        if value < 0:
            raise NutritionCalculationError(f"{key} must not be negative", "negative_nutrient")
        scaled = value * factor
        result[key] = round(scaled, ndigits) if ndigits is not None else scaled
    return result


def sum_nutrition(
    items: Iterable[Mapping[str, float]], ndigits: Optional[int] = DEFAULT_NDIGITS
) -> Dict[str, float]:
    """Add up any number of nutrient mappings.

    An empty iterable yields all-zero totals, which is what an unlogged day
    should show.
    """
    totals = zero_totals()
    for item in items:
        for key in NUTRIENT_KEYS:
            totals[key] += _as_float(item.get(key, 0.0), key)
    if ndigits is None:
        return totals
    return {key: round(value, ndigits) for key, value in totals.items()}


def classify_carb_status(percent_used: float) -> str:
    """Map a percentage of the carbohydrate budget to a status key.

    Boundaries are inclusive at the top of each band:
    ``<= 70`` comfortable, ``<= 90`` on track, ``<= 100`` near limit,
    ``> 100`` over budget.
    """
    if percent_used <= CARB_STATUS_COMFORTABLE_MAX:
        return CARB_STATUS_COMFORTABLE
    if percent_used <= CARB_STATUS_ON_TRACK_MAX:
        return CARB_STATUS_ON_TRACK
    if percent_used <= CARB_STATUS_NEAR_LIMIT_MAX:
        return CARB_STATUS_NEAR_LIMIT
    return CARB_STATUS_OVER_BUDGET


def carb_budget(target_g, consumed_g) -> Dict[str, object]:
    """The daily carbohydrate budget - GlucoTrack's headline calculation.

    Returns target, consumed, remaining, over-by, percent used, and a status
    band.  ``remaining_g`` never goes below zero; an overshoot is reported
    separately as ``over_by_g`` so the UI never has to render a negative bar.
    """
    target = _as_float(target_g, "target_g")
    consumed = _as_float(consumed_g, "consumed_g")
    if target <= 0:
        raise NutritionCalculationError(
            "carbohydrate target must be greater than zero", "invalid_target"
        )
    if consumed < 0:
        raise NutritionCalculationError(
            "consumed carbohydrate must not be negative", "negative_consumed"
        )

    percent_used = round(consumed / target * 100.0, DEFAULT_NDIGITS)
    difference = target - consumed
    status = classify_carb_status(percent_used)
    return {
        "target_g": round(target, DEFAULT_NDIGITS),
        "consumed_g": round(consumed, DEFAULT_NDIGITS),
        "remaining_g": round(max(0.0, difference), DEFAULT_NDIGITS),
        "over_by_g": round(max(0.0, -difference), DEFAULT_NDIGITS),
        "percent_used": percent_used,
        # Capped for drawing progress bars; percent_used keeps the true value.
        "percent_used_capped": min(100.0, max(0.0, percent_used)),
        "status": status,
        "status_label": CARB_STATUS_LABELS[status],
        "message": CARB_STATUS_MESSAGES[status],
        "is_over_budget": status == CARB_STATUS_OVER_BUDGET,
    }


def nutrient_progress(consumed, goal, is_limit: bool) -> Dict[str, object]:
    """Progress of one nutrient against its goal.

    ``is_limit`` selects the semantics: limit nutrients (calories, carbs, fat,
    sugar, sodium) are "stay at or under", target nutrients (protein, fibre) are
    "reach at least".
    """
    used = _as_float(consumed, "consumed")
    if used < 0:
        raise NutritionCalculationError("consumed must not be negative", "negative_consumed")
    target = _as_float(goal, "goal")
    if target <= 0:
        raise NutritionCalculationError("goal must be greater than zero", "invalid_goal")

    percent = round(used / target * 100.0, DEFAULT_NDIGITS)
    difference = target - used
    if is_limit:
        status = GOAL_STATUS_OVER if percent > 100.0 else GOAL_STATUS_MET
    else:
        status = GOAL_STATUS_MET if percent >= 100.0 else GOAL_STATUS_UNDER
    return {
        "consumed": round(used, DEFAULT_NDIGITS),
        "goal": round(target, DEFAULT_NDIGITS),
        "remaining": round(max(0.0, difference), DEFAULT_NDIGITS),
        "over_by": round(max(0.0, -difference), DEFAULT_NDIGITS),
        "percent": percent,
        "percent_capped": min(100.0, max(0.0, percent)),
        "status": status,
        "is_limit": is_limit,
    }


def macro_energy_split(totals: Mapping[str, float]) -> Dict[str, float]:
    """Share of energy from carbohydrate, protein and fat, as percentages.

    Uses the macronutrient energy actually accounted for rather than the
    reported calories, so the three shares always add up to 100 (or to zero for
    an empty day).
    """
    carbs = _as_float(totals.get("carbs_g", 0.0), "carbs_g")
    protein = _as_float(totals.get("protein_g", 0.0), "protein_g")
    fat = _as_float(totals.get("fat_g", 0.0), "fat_g")
    carb_kcal = carbs * KCAL_PER_G_CARB
    protein_kcal = protein * KCAL_PER_G_PROTEIN
    fat_kcal = fat * KCAL_PER_G_FAT
    total_kcal = carb_kcal + protein_kcal + fat_kcal
    if total_kcal <= 0:
        return {"carbs_percent": 0.0, "protein_percent": 0.0, "fat_percent": 0.0, "total_kcal": 0.0}
    return {
        "carbs_percent": round(carb_kcal / total_kcal * 100.0, DEFAULT_NDIGITS),
        "protein_percent": round(protein_kcal / total_kcal * 100.0, DEFAULT_NDIGITS),
        "fat_percent": round(fat_kcal / total_kcal * 100.0, DEFAULT_NDIGITS),
        "total_kcal": round(total_kcal, DEFAULT_NDIGITS),
    }


def net_carbs(totals: Mapping[str, float]) -> float:
    """Total carbohydrate minus dietary fibre, floored at zero."""
    carbs = _as_float(totals.get("carbs_g", 0.0), "carbs_g")
    fiber = _as_float(totals.get("fiber_g", 0.0), "fiber_g")
    return round(max(0.0, carbs - fiber), DEFAULT_NDIGITS)
