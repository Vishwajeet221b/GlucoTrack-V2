"""Shared constants for GlucoTrack's calculation core.

This module has no dependencies on Flask, SQLAlchemy or any I/O, so it can be
imported by unit tests in isolation.
"""

from __future__ import annotations

# The seven nutrients GlucoTrack tracks, in canonical display order.
NUTRIENT_KEYS = (
    "calories",
    "carbs_g",
    "protein_g",
    "fat_g",
    "sugar_g",
    "fiber_g",
    "sodium_mg",
)

NUTRIENT_LABELS = {
    "calories": "Calories",
    "carbs_g": "Carbohydrates",
    "protein_g": "Protein",
    "fat_g": "Fat",
    "sugar_g": "Sugar",
    "fiber_g": "Fibre",
    "sodium_mg": "Sodium",
}

NUTRIENT_UNITS = {
    "calories": "kcal",
    "carbs_g": "g",
    "protein_g": "g",
    "fat_g": "g",
    "sugar_g": "g",
    "fiber_g": "g",
    "sodium_mg": "mg",
}

# Nutrients where staying at or below the goal is the desired outcome.  The
# remaining nutrients (protein, fibre) are targets to reach.
LIMIT_NUTRIENTS = ("calories", "carbs_g", "fat_g", "sugar_g", "sodium_mg")
TARGET_NUTRIENTS = ("protein_g", "fiber_g")

MEAL_TYPES = ("breakfast", "lunch", "dinner", "snack")
MEAL_LABELS = {
    "breakfast": "Breakfast",
    "lunch": "Lunch",
    "dinner": "Dinner",
    "snack": "Snack",
}

QUANTITY_UNITS = ("g", "serving")
UNIT_LABELS = {"g": "grams", "serving": "servings"}

# Energy density used for macro-share calculations (Atwater general factors).
KCAL_PER_G_CARB = 4.0
KCAL_PER_G_PROTEIN = 4.0
KCAL_PER_G_FAT = 9.0

# Default rounding applied to any nutrition value shown to a user.
DEFAULT_NDIGITS = 1

SEX_VALUES = ("male", "female", "other")
ACTIVITY_LEVELS = ("sedentary", "light", "moderate", "active", "very_active")
ACTIVITY_LABELS = {
    "sedentary": "Sedentary (little or no exercise)",
    "light": "Lightly active (1-3 days/week)",
    "moderate": "Moderately active (3-5 days/week)",
    "active": "Active (6-7 days/week)",
    "very_active": "Very active (physical job or twice-daily training)",
}
GOAL_TYPES = ("lose", "maintain", "gain")
GOAL_TYPE_LABELS = {
    "lose": "Lose weight",
    "maintain": "Maintain weight",
    "gain": "Gain weight",
}
DIETARY_PREFERENCES = ("none", "vegetarian", "eggetarian", "vegan")
DIETARY_PREFERENCE_LABELS = {
    "none": "No preference",
    "vegetarian": "Vegetarian",
    "eggetarian": "Vegetarian + eggs",
    "vegan": "Vegan",
}

FOOD_CATEGORIES = (
    "Grains & Cereals",
    "Breads & Bakery",
    "Legumes & Pulses",
    "Vegetables",
    "Fruits",
    "Dairy & Eggs",
    "Meat & Poultry",
    "Fish & Seafood",
    "Nuts & Seeds",
    "Oils & Fats",
    "Beverages",
    "Snacks & Sweets",
    "Indian Dishes",
    "Prepared Dishes",
    "Condiments & Spices",
    "Other",
)

# Number of days shown on the history/progress page.
HISTORY_WINDOW_DAYS = 7
