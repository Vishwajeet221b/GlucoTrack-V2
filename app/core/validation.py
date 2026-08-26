"""Input validation - one table of bounds, one error shape, no framework.

Every user-supplied value in GlucoTrack passes through this module.  It is pure
Python so the same rules are exercised by unit tests, by the JSON API and by the
HTML forms, and so the boundary-value and equivalence-class test suites have a
single documented specification to work against.

A validator collects *all* problems with a payload before raising, so a user
fixing a form sees every field that needs attention rather than one per attempt.

Bounds table (also reproduced in ``docs/TESTING.md``):

    field                 lower bound      upper bound
    ------------------------------------------------------
    name                  2 characters     80 characters
    email                 5 characters     120 characters
    password              8 characters     128 characters
    age                   13 years         120 years
    height_cm             90               250
    weight_kg             25               400
    goal calories         800 kcal         6000 kcal
    goal carbs_g          20 g             1000 g
    goal protein_g        10 g             500 g
    goal fat_g            10 g             400 g
    goal sugar_g          0 g              500 g
    goal fiber_g          5 g              200 g
    goal sodium_mg        200 mg           10000 mg
    entry quantity (g)    0.1 g            5000 g
    entry quantity (srv)  0.1 servings     50 servings
    entry log date        365 days ago     today
    food name             2 characters     80 characters
    serving_size_g        0.1 g            2000 g
    food calories/100 g   0 kcal           900 kcal
    food carbs/100 g      0 g              100 g
    food protein/100 g    0 g              100 g
    food fat/100 g        0 g              100 g
    food sugar/100 g      0 g              100 g
    food fiber/100 g      0 g              100 g
    food sodium/100 g     0 mg             40000 mg
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .constants import (
    ACTIVITY_LEVELS,
    DIETARY_PREFERENCES,
    FOOD_CATEGORIES,
    GOAL_TYPES,
    MEAL_TYPES,
    QUANTITY_UNITS,
    SEX_VALUES,
)
from .nutrition import (
    MAX_QUANTITY_GRAMS,
    MAX_QUANTITY_SERVINGS,
    MAX_SERVING_SIZE_G,
    MIN_QUANTITY,
    MIN_SERVING_SIZE_G,
)

# --------------------------------------------------------------------------- #
# Bounds
# --------------------------------------------------------------------------- #
NAME_MIN, NAME_MAX = 2, 80
EMAIL_MIN, EMAIL_MAX = 5, 120
PASSWORD_MIN, PASSWORD_MAX = 8, 128

AGE_MIN, AGE_MAX = 13, 120
HEIGHT_MIN, HEIGHT_MAX = 90.0, 250.0
WEIGHT_MIN, WEIGHT_MAX = 25.0, 400.0

GOAL_BOUNDS: Dict[str, Tuple[float, float]] = {
    "calories": (800.0, 6000.0),
    "carbs_g": (20.0, 1000.0),
    "protein_g": (10.0, 500.0),
    "fat_g": (10.0, 400.0),
    "sugar_g": (0.0, 500.0),
    "fiber_g": (5.0, 200.0),
    "sodium_mg": (200.0, 10000.0),
}

FOOD_NUTRIENT_BOUNDS: Dict[str, Tuple[float, float]] = {
    "calories": (0.0, 900.0),
    "carbs_g": (0.0, 100.0),
    "protein_g": (0.0, 100.0),
    "fat_g": (0.0, 100.0),
    "sugar_g": (0.0, 100.0),
    "fiber_g": (0.0, 100.0),
    "sodium_mg": (0.0, 40000.0),
}

MAX_BACKDATE_DAYS = 365
SEARCH_QUERY_MAX = 60
PAGE_SIZE_MIN, PAGE_SIZE_MAX, PAGE_SIZE_DEFAULT = 1, 50, 20
PAGE_MAX = 500
NOTE_MAX = 200
SERVING_DESCRIPTION_MAX = 60

# Deliberately permissive but structurally strict: exactly one "@", a dot in the
# domain, no whitespace.  Stricter than a naive "contains @" check and far more
# predictable to test than a full RFC 5322 grammar.
EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


@dataclass(frozen=True)
class FieldIssue:
    field: str
    code: str
    message: str

    def to_dict(self) -> Dict[str, str]:
        return {"field": self.field, "code": self.code, "message": self.message}


class ValidationError(Exception):
    """Carries one or more :class:`FieldIssue` objects."""

    def __init__(self, issues: Iterable[FieldIssue], message: str = "Please correct the highlighted fields.") -> None:
        self.issues: List[FieldIssue] = list(issues)
        self.message = message
        super().__init__(message)

    @property
    def fields(self) -> List[Dict[str, str]]:
        return [issue.to_dict() for issue in self.issues]

    def first_message(self) -> str:
        return self.issues[0].message if self.issues else self.message

    def by_field(self) -> Dict[str, str]:
        out: Dict[str, str] = {}
        for issue in self.issues:
            out.setdefault(issue.field, issue.message)
        return out


class _Collector:
    """Accumulates field issues and raises them together."""

    def __init__(self) -> None:
        self.issues: List[FieldIssue] = []

    def add(self, field: str, code: str, message: str) -> None:
        self.issues.append(FieldIssue(field, code, message))

    def raise_if_any(self, message: str = "Please correct the highlighted fields.") -> None:
        if self.issues:
            raise ValidationError(self.issues, message)


# --------------------------------------------------------------------------- #
# Primitive cleaners
# --------------------------------------------------------------------------- #
def clean_text(
    collector: _Collector,
    raw: Any,
    field: str,
    label: str,
    minimum: int,
    maximum: int,
    required: bool = True,
    default: Optional[str] = None,
) -> Optional[str]:
    if raw is None:
        raw = ""
    if not isinstance(raw, str):
        raw = str(raw)
    value = raw.strip()
    if value == "":
        if required:
            collector.add(field, "required", f"{label} is required.")
            return None
        return default
    if len(value) < minimum:
        collector.add(field, "too_short", f"{label} must be at least {minimum} characters.")
        return None
    if len(value) > maximum:
        collector.add(field, "too_long", f"{label} must be at most {maximum} characters.")
        return None
    return value


def clean_email(collector: _Collector, raw: Any, field: str = "email") -> Optional[str]:
    value = clean_text(collector, raw, field, "Email address", EMAIL_MIN, EMAIL_MAX)
    if value is None:
        return None
    normalised = value.lower()
    if not EMAIL_PATTERN.match(normalised):
        collector.add(field, "invalid_format", "Enter a valid email address, for example you@example.com.")
        return None
    return normalised


def clean_password(collector: _Collector, raw: Any, field: str = "password") -> Optional[str]:
    if raw is None:
        raw = ""
    if not isinstance(raw, str):
        raw = str(raw)
    # Passwords are never stripped: leading and trailing spaces are legitimate.
    if raw == "":
        collector.add(field, "required", "Password is required.")
        return None
    if len(raw) < PASSWORD_MIN:
        collector.add(field, "too_short", f"Password must be at least {PASSWORD_MIN} characters.")
        return None
    if len(raw) > PASSWORD_MAX:
        collector.add(field, "too_long", f"Password must be at most {PASSWORD_MAX} characters.")
        return None
    if not re.search(r"[A-Za-z]", raw):
        collector.add(field, "needs_letter", "Password must contain at least one letter.")
        return None
    if not re.search(r"[0-9]", raw):
        collector.add(field, "needs_digit", "Password must contain at least one number.")
        return None
    return raw


def clean_number(
    collector: _Collector,
    raw: Any,
    field: str,
    label: str,
    minimum: float,
    maximum: float,
    integer: bool = False,
    required: bool = True,
    default: Optional[float] = None,
):
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        if required:
            collector.add(field, "required", f"{label} is required.")
            return None
        return default
    if isinstance(raw, bool):
        collector.add(field, "not_a_number", f"{label} must be a number.")
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        collector.add(field, "not_a_number", f"{label} must be a number.")
        return None
    if value != value or value in (float("inf"), float("-inf")):
        collector.add(field, "not_a_number", f"{label} must be a number.")
        return None
    if integer:
        if abs(value - round(value)) > 1e-9:
            collector.add(field, "not_an_integer", f"{label} must be a whole number.")
            return None
        value = int(round(value))
    if value < minimum:
        collector.add(field, "too_small", f"{label} must be at least {_fmt(minimum)}.")
        return None
    if value > maximum:
        collector.add(field, "too_large", f"{label} must be at most {_fmt(maximum)}.")
        return None
    return value


def _fmt(value: float) -> str:
    return f"{int(value)}" if float(value).is_integer() else f"{value:g}"


def clean_choice(
    collector: _Collector,
    raw: Any,
    field: str,
    label: str,
    allowed: Sequence[str],
    required: bool = True,
    default: Optional[str] = None,
) -> Optional[str]:
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        if required:
            collector.add(field, "required", f"{label} is required.")
            return None
        return default
    value = str(raw).strip()
    if value not in allowed:
        collector.add(field, "invalid_choice", f"{label} must be one of: {', '.join(allowed)}.")
        return None
    return value


_UNSET = object()


def clean_date(
    collector: _Collector,
    raw: Any,
    field: str,
    label: str,
    today: Optional[date] = None,
    max_backdate_days: int = MAX_BACKDATE_DAYS,
    allow_future: bool = False,
    required: bool = True,
    default: Any = _UNSET,
) -> Optional[date]:
    """Parse a ``YYYY-MM-DD`` date.

    When the value is absent and not required, ``default`` is returned; it
    defaults to ``today``.  Pass ``default=None`` to mean "leave unchanged",
    which is what an update payload needs.
    """
    reference = today or date.today()
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        if required:
            collector.add(field, "required", f"{label} is required.")
            return None
        return reference if default is _UNSET else default
    if isinstance(raw, datetime):
        value = raw.date()
    elif isinstance(raw, date):
        value = raw
    else:
        try:
            value = datetime.strptime(str(raw).strip(), "%Y-%m-%d").date()
        except ValueError:
            collector.add(field, "invalid_format", f"{label} must be a date in YYYY-MM-DD format.")
            return None
    if not allow_future and value > reference:
        collector.add(field, "in_future", "You cannot log food for a future date.")
        return None
    earliest = reference - timedelta(days=max_backdate_days)
    if value < earliest:
        collector.add(
            field,
            "too_old",
            f"{label} cannot be more than {max_backdate_days} days in the past.",
        )
        return None
    return value


# --------------------------------------------------------------------------- #
# Payload validators
# --------------------------------------------------------------------------- #
def validate_registration(payload: Mapping[str, Any]) -> Dict[str, Any]:
    collector = _Collector()
    name = clean_text(collector, payload.get("name"), "name", "Name", NAME_MIN, NAME_MAX)
    email = clean_email(collector, payload.get("email"))
    password = clean_password(collector, payload.get("password"))
    confirm = payload.get("confirm_password")
    if confirm is not None and str(confirm) != "":
        if password is not None and str(confirm) != password:
            collector.add("confirm_password", "mismatch", "The two passwords do not match.")
    collector.raise_if_any("Registration could not be completed.")
    return {"name": name, "email": email, "password": password}


def validate_login(payload: Mapping[str, Any]) -> Dict[str, Any]:
    collector = _Collector()
    email = clean_email(collector, payload.get("email"))
    raw_password = payload.get("password")
    if raw_password is None or str(raw_password) == "":
        collector.add("password", "required", "Password is required.")
    collector.raise_if_any("Sign in could not be completed.")
    return {"email": email, "password": str(raw_password)}


def validate_password_change(payload: Mapping[str, Any]) -> Dict[str, Any]:
    collector = _Collector()
    current = payload.get("current_password")
    if current is None or str(current) == "":
        collector.add("current_password", "required", "Your current password is required.")
    new_password = clean_password(collector, payload.get("new_password"), "new_password")
    confirm = payload.get("confirm_password")
    if new_password is not None and confirm is not None and str(confirm) != new_password:
        collector.add("confirm_password", "mismatch", "The two passwords do not match.")
    collector.raise_if_any("Password could not be changed.")
    return {"current_password": str(current), "new_password": new_password}


def validate_profile(payload: Mapping[str, Any]) -> Dict[str, Any]:
    collector = _Collector()
    result = {
        "age": clean_number(collector, payload.get("age"), "age", "Age", AGE_MIN, AGE_MAX, integer=True),
        "sex": clean_choice(collector, payload.get("sex"), "sex", "Sex", SEX_VALUES),
        "height_cm": clean_number(
            collector, payload.get("height_cm"), "height_cm", "Height (cm)", HEIGHT_MIN, HEIGHT_MAX
        ),
        "weight_kg": clean_number(
            collector, payload.get("weight_kg"), "weight_kg", "Weight (kg)", WEIGHT_MIN, WEIGHT_MAX
        ),
        "activity_level": clean_choice(
            collector, payload.get("activity_level"), "activity_level", "Activity level", ACTIVITY_LEVELS
        ),
        "goal_type": clean_choice(
            collector, payload.get("goal_type"), "goal_type", "Weight goal", GOAL_TYPES
        ),
        "dietary_preference": clean_choice(
            collector,
            payload.get("dietary_preference"),
            "dietary_preference",
            "Dietary preference",
            DIETARY_PREFERENCES,
            required=False,
            default="none",
        ),
    }
    collector.raise_if_any("Your profile could not be saved.")
    return result


def validate_goals(payload: Mapping[str, Any]) -> Dict[str, Any]:
    collector = _Collector()
    labels = {
        "calories": "Calorie goal",
        "carbs_g": "Carbohydrate goal (g)",
        "protein_g": "Protein goal (g)",
        "fat_g": "Fat goal (g)",
        "sugar_g": "Sugar goal (g)",
        "fiber_g": "Fibre goal (g)",
        "sodium_mg": "Sodium goal (mg)",
    }
    result: Dict[str, Any] = {}
    for key, (low, high) in GOAL_BOUNDS.items():
        result[key] = clean_number(
            collector, payload.get(key), key, labels[key], low, high, integer=True
        )

    # Cross-field rules.  Only checked once the individual fields are sound,
    # otherwise a single bad number produces a cascade of confusing messages.
    if not collector.issues:
        if result["sugar_g"] > result["carbs_g"]:
            collector.add(
                "sugar_g",
                "sugar_exceeds_carbs",
                "Sugar is part of carbohydrate, so the sugar goal cannot exceed the carbohydrate goal.",
            )
        if result["fiber_g"] > result["carbs_g"]:
            collector.add(
                "fiber_g",
                "fiber_exceeds_carbs",
                "Fibre is part of carbohydrate, so the fibre goal cannot exceed the carbohydrate goal.",
            )
        macro_kcal = result["carbs_g"] * 4 + result["protein_g"] * 4 + result["fat_g"] * 9
        # A 35% tolerance keeps low-carb and high-protein plans usable while
        # still catching goals that cannot physically fit the calorie target.
        if macro_kcal > result["calories"] * 1.35:
            collector.add(
                "calories",
                "macros_exceed_calories",
                f"Your macronutrient goals add up to about {int(macro_kcal)} kcal, which is far above "
                f"your {result['calories']} kcal calorie goal.",
            )
        elif macro_kcal < result["calories"] * 0.5:
            collector.add(
                "calories",
                "macros_below_calories",
                f"Your macronutrient goals only add up to about {int(macro_kcal)} kcal, which is far below "
                f"your {result['calories']} kcal calorie goal.",
            )
    collector.raise_if_any("Your daily goals could not be saved.")
    return result


def validate_entry(payload: Mapping[str, Any], today: Optional[date] = None) -> Dict[str, Any]:
    collector = _Collector()
    food_id = clean_number(
        collector, payload.get("food_id"), "food_id", "Food", 1, 10**9, integer=True
    )
    meal_type = clean_choice(
        collector, payload.get("meal_type"), "meal_type", "Meal", MEAL_TYPES
    )
    unit = clean_choice(
        collector, payload.get("unit"), "unit", "Unit", QUANTITY_UNITS, required=False, default="serving"
    )
    maximum = MAX_QUANTITY_GRAMS if unit == "g" else MAX_QUANTITY_SERVINGS
    quantity = clean_number(
        collector, payload.get("quantity"), "quantity", "Quantity", MIN_QUANTITY, maximum
    )
    # An absent date means "today", which is what a quick-add from the dashboard
    # wants; an explicitly wrong date is still rejected.
    log_date = clean_date(
        collector, payload.get("log_date"), "log_date", "Date", today=today, required=False
    )
    note = clean_text(
        collector, payload.get("note"), "note", "Note", 0, NOTE_MAX, required=False, default=None
    )
    collector.raise_if_any("This food could not be added to your log.")
    return {
        "food_id": food_id,
        "meal_type": meal_type,
        "unit": unit,
        "quantity": quantity,
        "log_date": log_date,
        "note": note,
    }


def validate_entry_update(payload: Mapping[str, Any], today: Optional[date] = None) -> Dict[str, Any]:
    """Editing an entry: quantity, unit, meal and date may change; food may not."""
    collector = _Collector()
    meal_type = clean_choice(collector, payload.get("meal_type"), "meal_type", "Meal", MEAL_TYPES)
    unit = clean_choice(
        collector, payload.get("unit"), "unit", "Unit", QUANTITY_UNITS, required=False, default="serving"
    )
    maximum = MAX_QUANTITY_GRAMS if unit == "g" else MAX_QUANTITY_SERVINGS
    quantity = clean_number(
        collector, payload.get("quantity"), "quantity", "Quantity", MIN_QUANTITY, maximum
    )
    # An absent date on an update means "leave the date alone", not "move it to
    # today" - silently relocating an entry the user did not mention would be a
    # data-loss bug.
    log_date = clean_date(
        collector,
        payload.get("log_date"),
        "log_date",
        "Date",
        today=today,
        required=False,
        default=None,
    )
    note = clean_text(
        collector, payload.get("note"), "note", "Note", 0, NOTE_MAX, required=False, default=None
    )
    collector.raise_if_any("This entry could not be updated.")
    return {
        "meal_type": meal_type,
        "unit": unit,
        "quantity": quantity,
        "log_date": log_date,
        "note": note,
    }


def validate_custom_food(payload: Mapping[str, Any]) -> Dict[str, Any]:
    collector = _Collector()
    result: Dict[str, Any] = {
        "name": clean_text(collector, payload.get("name"), "name", "Food name", NAME_MIN, NAME_MAX),
        "category": clean_choice(
            collector,
            payload.get("category"),
            "category",
            "Category",
            FOOD_CATEGORIES,
            required=False,
            default="Other",
        ),
        "serving_description": clean_text(
            collector,
            payload.get("serving_description"),
            "serving_description",
            "Serving description",
            1,
            SERVING_DESCRIPTION_MAX,
            required=False,
            default="1 serving",
        ),
        "serving_size_g": clean_number(
            collector,
            payload.get("serving_size_g"),
            "serving_size_g",
            "Serving size (g)",
            MIN_SERVING_SIZE_G,
            MAX_SERVING_SIZE_G,
        ),
    }
    labels = {
        "calories": "Calories per 100 g",
        "carbs_g": "Carbohydrate per 100 g",
        "protein_g": "Protein per 100 g",
        "fat_g": "Fat per 100 g",
        "sugar_g": "Sugar per 100 g",
        "fiber_g": "Fibre per 100 g",
        "sodium_mg": "Sodium per 100 g",
    }
    for key, (low, high) in FOOD_NUTRIENT_BOUNDS.items():
        result[key] = clean_number(collector, payload.get(key), key, labels[key], low, high)

    if not collector.issues:
        if result["sugar_g"] > result["carbs_g"]:
            collector.add(
                "sugar_g",
                "sugar_exceeds_carbs",
                "Sugar cannot be more than total carbohydrate.",
            )
        if result["fiber_g"] > result["carbs_g"]:
            collector.add(
                "fiber_g",
                "fiber_exceeds_carbs",
                "Fibre cannot be more than total carbohydrate.",
            )
        macro_total = result["carbs_g"] + result["protein_g"] + result["fat_g"]
        if macro_total > 100.0:
            collector.add(
                "carbs_g",
                "macros_exceed_100g",
                f"Carbohydrate, protein and fat add up to {macro_total:g} g per 100 g, which is impossible.",
            )
    collector.raise_if_any("This food could not be saved.")
    return result


def energy_consistency_warning(nutrients: Mapping[str, float], tolerance: float = 0.30) -> Optional[str]:
    """Non-blocking sanity note comparing stated calories with 4/4/9 energy.

    Returned as a warning rather than an error: alcohol, polyols and rounding on
    a packet label all make small mismatches legitimate.
    """
    try:
        calories = float(nutrients.get("calories", 0) or 0)
        carbs = float(nutrients.get("carbs_g", 0) or 0)
        fiber = float(nutrients.get("fiber_g", 0) or 0)
        protein = float(nutrients.get("protein_g", 0) or 0)
        fat = float(nutrients.get("fat_g", 0) or 0)
    except (TypeError, ValueError):
        return None
    if calories < 20:
        return None
    atwater = max(0.0, carbs - fiber) * 4 + protein * 4 + fat * 9
    if atwater <= 0:
        return None
    ratio = atwater / calories
    if ratio < 1 - tolerance or ratio > 1 + tolerance:
        return (
            f"Heads up: the macronutrients you entered work out to about {int(round(atwater))} kcal, "
            f"but you entered {int(round(calories))} kcal. The food was saved as entered - "
            "double-check the label if that looks wrong."
        )
    return None


def validate_search(payload: Mapping[str, Any]) -> Dict[str, Any]:
    """Search and pagination parameters. Never raises for a blank query."""
    collector = _Collector()
    raw_query = payload.get("q") or ""
    query = str(raw_query).strip()[:SEARCH_QUERY_MAX]
    category = payload.get("category") or ""
    category = str(category).strip()
    if category and category not in FOOD_CATEGORIES:
        category = ""
    page = clean_number(
        collector, payload.get("page"), "page", "Page", 1, PAGE_MAX, integer=True, required=False, default=1
    ) or 1
    per_page = clean_number(
        collector,
        payload.get("per_page"),
        "per_page",
        "Results per page",
        PAGE_SIZE_MIN,
        PAGE_SIZE_MAX,
        integer=True,
        required=False,
        default=PAGE_SIZE_DEFAULT,
    ) or PAGE_SIZE_DEFAULT
    collector.raise_if_any("Search parameters are not valid.")
    scope = clean_choice(
        collector,
        payload.get("scope"),
        "scope",
        "Scope",
        ("all", "custom", "library"),
        required=False,
        default="all",
    )
    collector.raise_if_any("Search parameters are not valid.")
    return {
        "q": query,
        "category": category,
        "page": int(page),
        "per_page": int(per_page),
        "scope": scope or "all",
    }
