"""Recommended daily nutrition goals derived from a user's profile.

Pure functions again - no database.  The recommendation chain is:

    Mifflin-St Jeor  ->  BMR
    BMR x activity   ->  TDEE (total daily energy expenditure)
    TDEE x goal      ->  target calories
    target calories  ->  macronutrient and micronutrient targets

Reference equations and split, so nothing here is invented:
  * Mifflin-St Jeor (1990) resting metabolic rate equation.
  * Activity factors 1.2 / 1.375 / 1.55 / 1.725 / 1.9 as published with it.
  * Weight change: -15% of TDEE to lose, +10% to gain - roughly 0.3-0.5 kg per
    week at typical intakes.
  * Macronutrient split 45% carbohydrate / 20% protein / 35% fat, inside the
    acceptable macronutrient distribution ranges and deliberately at the lower
    end for carbohydrate.
  * Fibre 14 g per 1000 kcal (dietary reference intake).
  * Free sugars under 10% of energy (WHO).
  * Sodium under 2000 mg per day (WHO).
"""

from __future__ import annotations

import math
from typing import Dict, Mapping

from .constants import (
    ACTIVITY_LEVELS,
    GOAL_TYPES,
    KCAL_PER_G_CARB,
    KCAL_PER_G_FAT,
    KCAL_PER_G_PROTEIN,
    SEX_VALUES,
)

ACTIVITY_FACTORS = {
    "sedentary": 1.2,
    "light": 1.375,
    "moderate": 1.55,
    "active": 1.725,
    "very_active": 1.9,
}

GOAL_ADJUSTMENTS = {
    "lose": -0.15,
    "maintain": 0.0,
    "gain": 0.10,
}

CARB_ENERGY_SHARE = 0.45
PROTEIN_ENERGY_SHARE = 0.20
FAT_ENERGY_SHARE = 0.35
SUGAR_ENERGY_SHARE = 0.10
FIBER_G_PER_1000_KCAL = 14.0
SODIUM_MG_TARGET = 2000

# The recommendation is clamped so an extreme profile can never produce an
# unsafe target.  These match the accepted range for a manually entered goal.
MIN_RECOMMENDED_CALORIES = 1200
MAX_RECOMMENDED_CALORIES = 4500

DEFAULT_GOALS = {
    "calories": 2000,
    "carbs_g": 225,
    "protein_g": 100,
    "fat_g": 78,
    "sugar_g": 50,
    "fiber_g": 28,
    "sodium_mg": 2000,
}


class GoalCalculationError(ValueError):
    """Raised when a profile cannot support a goal recommendation."""


def round_half_up(value: float) -> int:
    """Round to the nearest integer, halves going up.

    Python's built-in ``round`` rounds halves to even, so ``round(212.5)`` is
    212 rather than 213.  A goal recommendation is easier to explain - and to
    write a test for - if halves always go up.
    """
    return int(math.floor(float(value) + 0.5))


def _positive(value, field: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise GoalCalculationError(f"{field} must be a number") from None
    if result != result or result <= 0:
        raise GoalCalculationError(f"{field} must be greater than zero")
    return result


def basal_metabolic_rate(sex: str, weight_kg, height_cm, age) -> float:
    """Mifflin-St Jeor resting metabolic rate in kcal/day.

    ``sex`` of ``"other"`` uses the mean of the male and female constants rather
    than defaulting to one of them.
    """
    if sex not in SEX_VALUES:
        raise GoalCalculationError(f"sex must be one of {', '.join(SEX_VALUES)}")
    weight = _positive(weight_kg, "weight_kg")
    height = _positive(height_cm, "height_cm")
    years = _positive(age, "age")
    base = 10.0 * weight + 6.25 * height - 5.0 * years
    constants = {"male": 5.0, "female": -161.0, "other": (5.0 - 161.0) / 2.0}
    return base + constants[sex]


def total_daily_energy_expenditure(bmr: float, activity_level: str) -> float:
    if activity_level not in ACTIVITY_LEVELS:
        raise GoalCalculationError(f"activity_level must be one of {', '.join(ACTIVITY_LEVELS)}")
    return bmr * ACTIVITY_FACTORS[activity_level]


def target_calories(tdee: float, goal_type: str) -> int:
    if goal_type not in GOAL_TYPES:
        raise GoalCalculationError(f"goal_type must be one of {', '.join(GOAL_TYPES)}")
    adjusted = tdee * (1.0 + GOAL_ADJUSTMENTS[goal_type])
    clamped = min(float(MAX_RECOMMENDED_CALORIES), max(float(MIN_RECOMMENDED_CALORIES), adjusted))
    # Round to the nearest 10 kcal: a goal of 2143 kcal implies false precision.
    return round_half_up(clamped / 10.0) * 10


def goals_from_calories(calories: int) -> Dict[str, int]:
    """Turn a calorie target into the full set of seven daily goals."""
    kcal = _positive(calories, "calories")
    return {
        "calories": round_half_up(kcal),
        "carbs_g": round_half_up(kcal * CARB_ENERGY_SHARE / KCAL_PER_G_CARB),
        "protein_g": round_half_up(kcal * PROTEIN_ENERGY_SHARE / KCAL_PER_G_PROTEIN),
        "fat_g": round_half_up(kcal * FAT_ENERGY_SHARE / KCAL_PER_G_FAT),
        "sugar_g": round_half_up(kcal * SUGAR_ENERGY_SHARE / KCAL_PER_G_CARB),
        "fiber_g": round_half_up(kcal / 1000.0 * FIBER_G_PER_1000_KCAL),
        "sodium_mg": SODIUM_MG_TARGET,
    }


def recommend_goals(profile: Mapping[str, object]) -> Dict[str, object]:
    """Full recommendation for a profile mapping.

    Expects ``sex``, ``age``, ``height_cm``, ``weight_kg``, ``activity_level``
    and ``goal_type``.  Returns the seven goals plus the intermediate BMR and
    TDEE values so the UI can explain where the numbers came from.
    """
    required = ("sex", "age", "height_cm", "weight_kg", "activity_level", "goal_type")
    missing = [field for field in required if profile.get(field) in (None, "")]
    if missing:
        raise GoalCalculationError(
            "complete your profile first - missing: " + ", ".join(missing)
        )

    bmr = basal_metabolic_rate(
        str(profile["sex"]), profile["weight_kg"], profile["height_cm"], profile["age"]
    )
    tdee = total_daily_energy_expenditure(bmr, str(profile["activity_level"]))
    calories = target_calories(tdee, str(profile["goal_type"]))
    goals = goals_from_calories(calories)
    return {
        "goals": goals,
        "bmr": int(round(bmr)),
        "tdee": int(round(tdee)),
        "explanation": (
            f"Mifflin-St Jeor gives a resting rate of {int(round(bmr))} kcal. "
            f"Multiplied by your activity level that is {int(round(tdee))} kcal per day, "
            f"adjusted to {calories} kcal for your weight goal. Carbohydrate is set at "
            f"{int(CARB_ENERGY_SHARE * 100)}% of energy, protein at "
            f"{int(PROTEIN_ENERGY_SHARE * 100)}% and fat at {int(FAT_ENERGY_SHARE * 100)}%."
        ),
    }


def body_mass_index(weight_kg, height_cm) -> Dict[str, object]:
    """BMI plus the WHO category, shown alongside the profile."""
    weight = _positive(weight_kg, "weight_kg")
    height = _positive(height_cm, "height_cm")
    # Categorise on the *rounded* value, so the category always agrees with the
    # BMI figure shown next to it.
    bmi = round(weight / ((height / 100.0) ** 2), 1)
    if bmi < 18.5:
        category = "Underweight"
    elif bmi < 25.0:
        category = "Normal weight"
    elif bmi < 30.0:
        category = "Overweight"
    else:
        category = "Obese"
    return {"bmi": bmi, "category": category}
