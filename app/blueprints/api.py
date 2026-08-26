"""JSON API, version 1.

Conventions:
  * success  ->  ``{"data": ...}``            (200, or 201 on create)
  * failure  ->  ``{"error": {"code", "message", "fields"?}}``
  * every route except ``/health``, ``/auth/register`` and ``/auth/login``
    requires an authenticated session and only ever touches that user's rows.

The API is the same code path the web UI uses, so an API-level integration test
and a browser test exercise the same logic.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict

from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user, login_required, login_user, logout_user

from ..core.constants import (
    ACTIVITY_LEVELS,
    DIETARY_PREFERENCES,
    FOOD_CATEGORIES,
    GOAL_TYPES,
    HISTORY_WINDOW_DAYS,
    MEAL_TYPES,
    NUTRIENT_KEYS,
    QUANTITY_UNITS,
    SEX_VALUES,
)
from ..core.nutrition import (
    MAX_QUANTITY_GRAMS,
    MAX_QUANTITY_SERVINGS,
    MIN_QUANTITY,
    quantity_to_grams,
    scale_per_100g,
)
from ..core.scoring import meal_balance_score
from ..core.validation import (
    GOAL_BOUNDS,
    FOOD_NUTRIENT_BOUNDS,
    ValidationError,
    energy_consistency_warning,
    validate_custom_food,
    validate_entry,
    validate_entry_update,
    validate_goals,
    validate_login,
    validate_profile,
    validate_registration,
    validate_search,
)
from ..errors import ApiError, BadRequest, TooManyRequests
from ..services import dashboard_service, entry_service, food_service, user_service

api_bp = Blueprint("api", __name__, url_prefix="/api/v1")


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def ok(data: Any, status: int = 200):
    return jsonify({"data": data}), status


def payload() -> Dict[str, Any]:
    """Accept a JSON body or a form body, so both surfaces share one handler."""
    if request.is_json:
        body = request.get_json(silent=True)
        if body is None:
            raise BadRequest("Request body is not valid JSON.", code="invalid_json")
        if not isinstance(body, dict):
            raise BadRequest("Request body must be a JSON object.", code="invalid_json")
        return body
    return {key: value for key, value in request.form.items()}


def parse_date_arg(name: str = "date", default: date | None = None) -> date:
    raw = request.args.get(name)
    if not raw:
        return default or date.today()
    try:
        return datetime.strptime(raw.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise BadRequest(
            f"'{name}' must be a date in YYYY-MM-DD format.", code="invalid_date"
        ) from None


# --------------------------------------------------------------------------- #
# Meta
# --------------------------------------------------------------------------- #
@api_bp.get("/health")
def health():
    from .. import __version__

    return ok(
        {
            "status": "ok",
            "version": __version__,
            "library_foods": food_service.library_size(),
            "server_date": date.today().isoformat(),
        }
    )


@api_bp.get("/meta")
def meta():
    """Enumerations and bounds, so a client never has to hard-code them."""
    return ok(
        {
            "meal_types": list(MEAL_TYPES),
            "quantity_units": list(QUANTITY_UNITS),
            "nutrients": list(NUTRIENT_KEYS),
            "food_categories": list(FOOD_CATEGORIES),
            "sex_values": list(SEX_VALUES),
            "activity_levels": list(ACTIVITY_LEVELS),
            "goal_types": list(GOAL_TYPES),
            "dietary_preferences": list(DIETARY_PREFERENCES),
            "bounds": {
                "quantity": {
                    "min": MIN_QUANTITY,
                    "max_grams": MAX_QUANTITY_GRAMS,
                    "max_servings": MAX_QUANTITY_SERVINGS,
                },
                "goals": {key: {"min": low, "max": high} for key, (low, high) in GOAL_BOUNDS.items()},
                "food_per_100g": {
                    key: {"min": low, "max": high} for key, (low, high) in FOOD_NUTRIENT_BOUNDS.items()
                },
            },
        }
    )


# --------------------------------------------------------------------------- #
# Authentication
# --------------------------------------------------------------------------- #
@api_bp.post("/auth/register")
def api_register():
    data = validate_registration(payload())
    user = user_service.register_user(data)
    login_user(user)
    return ok(user.to_dict(), 201)


@api_bp.post("/auth/login")
def api_login():
    body = payload()
    identifier = str(body.get("email") or "").strip().lower()
    throttle = current_app.extensions["login_throttle"]
    decision = throttle.check(identifier)
    if not decision.allowed:
        raise TooManyRequests(decision.message, code="too_many_login_attempts")
    data = validate_login(body)
    try:
        user = user_service.authenticate(data["email"], data["password"])
    except ApiError:
        throttle.record_failure(identifier, request.remote_addr)
        raise
    throttle.clear(identifier)
    login_user(user, remember=bool(body.get("remember")))
    return ok(user.to_dict())


@api_bp.post("/auth/logout")
@login_required
def api_logout():
    logout_user()
    return ok({"signed_out": True})


@api_bp.get("/auth/me")
@login_required
def api_me():
    return ok(current_user.to_dict())


# --------------------------------------------------------------------------- #
# Profile and goals
# --------------------------------------------------------------------------- #
@api_bp.get("/profile")
@login_required
def get_profile():
    return ok({"profile": user_service.profile_summary(current_user)})


@api_bp.put("/profile")
@login_required
def put_profile():
    data = validate_profile(payload())
    user_service.save_profile(current_user, data)
    return ok({"profile": user_service.profile_summary(current_user)})


@api_bp.get("/goals")
@login_required
def get_goals():
    goal = current_user.goal
    return ok({"goals": goal.to_dict() if goal else None})


@api_bp.put("/goals")
@login_required
def put_goals():
    data = validate_goals(payload())
    goal = user_service.save_goals(current_user, data, source="custom")
    return ok({"goals": goal.to_dict()})


@api_bp.get("/goals/suggest")
@login_required
def suggest_goals():
    return ok(user_service.suggest_goals(current_user))


@api_bp.post("/goals/apply-suggestion")
@login_required
def apply_suggested_goals():
    suggestion = user_service.suggest_goals(current_user)
    goal = user_service.save_goals(current_user, suggestion["goals"], source="recommended")
    return ok({"goals": goal.to_dict(), "explanation": suggestion["explanation"]})


# --------------------------------------------------------------------------- #
# Foods
# --------------------------------------------------------------------------- #
@api_bp.get("/foods")
@login_required
def list_foods():
    params = validate_search(request.args)
    result = food_service.search_foods(
        current_user.id,
        query=params["q"],
        category=params["category"],
        scope=params["scope"],
        page=params["page"],
        per_page=params["per_page"],
    )
    return ok(
        {
            "items": [food.to_dict() for food in result["items"]],
            "pagination": {
                "total": result["total"],
                "page": result["page"],
                "per_page": result["per_page"],
                "total_pages": result["total_pages"],
                "has_prev": result["has_prev"],
                "has_next": result["has_next"],
            },
            "query": result["query"],
            "category": result["category"],
            "scope": result["scope"],
        }
    )


@api_bp.get("/foods/categories")
@login_required
def list_food_categories():
    return ok({"categories": food_service.available_categories(current_user.id)})


@api_bp.get("/foods/<int:food_id>")
@login_required
def get_food(food_id: int):
    food = food_service.get_visible_food(food_id, current_user.id)
    detail = food.to_dict()
    detail["balance"] = meal_balance_score(food.per_serving)
    return ok({"food": detail})


@api_bp.get("/foods/<int:food_id>/preview")
@login_required
def preview_food(food_id: int):
    """Nutrition for a hypothetical quantity - powers the live add-food preview."""
    food = food_service.get_visible_food(food_id, current_user.id)
    unit = request.args.get("unit", "serving")
    if unit not in QUANTITY_UNITS:
        raise BadRequest(
            f"unit must be one of {', '.join(QUANTITY_UNITS)}", code="invalid_unit"
        )
    try:
        quantity = float(request.args.get("quantity", 1))
    except (TypeError, ValueError):
        raise BadRequest("quantity must be a number.", code="invalid_quantity") from None
    grams = quantity_to_grams(quantity, unit, food.serving_size_g)
    nutrition = scale_per_100g(food.per_100g, grams)
    return ok(
        {
            "food": food.to_dict(include_serving=False),
            "quantity": quantity,
            "unit": unit,
            "grams": round(grams, 2),
            "nutrition": nutrition,
            "balance": meal_balance_score(nutrition),
        }
    )


@api_bp.post("/foods")
@login_required
def create_food():
    data = validate_custom_food(payload())
    food = food_service.create_custom_food(
        current_user.id, data, max_per_user=current_app.config["MAX_CUSTOM_FOODS_PER_USER"]
    )
    response: Dict[str, Any] = {"food": food.to_dict()}
    warning = energy_consistency_warning(data)
    if warning:
        response["warning"] = warning
    return ok(response, 201)


@api_bp.put("/foods/<int:food_id>")
@login_required
def update_food(food_id: int):
    food = food_service.get_own_custom_food(food_id, current_user.id)
    data = validate_custom_food(payload())
    food = food_service.update_custom_food(food, data)
    response: Dict[str, Any] = {"food": food.to_dict()}
    warning = energy_consistency_warning(data)
    if warning:
        response["warning"] = warning
    return ok(response)


@api_bp.delete("/foods/<int:food_id>")
@login_required
def delete_food(food_id: int):
    food = food_service.get_own_custom_food(food_id, current_user.id)
    name = food.name
    food_service.delete_custom_food(food)
    return ok({"deleted": True, "name": name})


# --------------------------------------------------------------------------- #
# Meal entries
# --------------------------------------------------------------------------- #
@api_bp.get("/entries")
@login_required
def list_entries():
    day = parse_date_arg("date")
    entries = entry_service.entries_for_day(current_user.id, day)
    grouped = entry_service.group_by_meal(entries)
    return ok(
        {
            "date": day.isoformat(),
            "entries": [entry.to_dict() for entry in entries],
            "by_meal": {
                meal: [entry.to_dict() for entry in rows] for meal, rows in grouped.items()
            },
            "count": len(entries),
        }
    )


@api_bp.post("/entries")
@login_required
def create_entry():
    data = validate_entry(payload())
    entry = entry_service.create_entry(
        current_user.id, data, max_per_day=current_app.config["MAX_ENTRIES_PER_DAY"]
    )
    return ok({"entry": entry.to_dict()}, 201)


@api_bp.get("/entries/<int:entry_id>")
@login_required
def get_entry(entry_id: int):
    entry = entry_service.get_own_entry(entry_id, current_user.id)
    return ok({"entry": entry.to_dict()})


@api_bp.put("/entries/<int:entry_id>")
@login_required
def update_entry(entry_id: int):
    entry = entry_service.get_own_entry(entry_id, current_user.id)
    data = validate_entry_update(payload())
    entry = entry_service.update_entry(entry, data)
    return ok({"entry": entry.to_dict()})


@api_bp.delete("/entries/<int:entry_id>")
@login_required
def delete_entry(entry_id: int):
    entry = entry_service.get_own_entry(entry_id, current_user.id)
    label = entry.food.name
    entry_service.delete_entry(entry)
    return ok({"deleted": True, "food_name": label})


# --------------------------------------------------------------------------- #
# Dashboard and history
# --------------------------------------------------------------------------- #
@api_bp.get("/dashboard")
@login_required
def dashboard():
    day = parse_date_arg("date")
    return ok(dashboard_service.build_day(current_user, day))


@api_bp.get("/history")
@login_required
def history():
    end = parse_date_arg("end")
    raw_days = request.args.get("days", HISTORY_WINDOW_DAYS)
    try:
        days = int(raw_days)
    except (TypeError, ValueError):
        raise BadRequest("'days' must be a whole number.", code="invalid_days") from None
    if days < 1 or days > 90:
        raise BadRequest("'days' must be between 1 and 90.", code="invalid_days")
    return ok(dashboard_service.build_history(current_user, end, days))


@api_bp.get("/score")
@login_required
def score_arbitrary_totals():
    """Score a set of nutrient totals supplied as query parameters.

    Exposed so the Meal Balance Score can be exercised directly - useful for
    equivalence-class and boundary testing without creating log entries.
    """
    totals = {}
    for key in NUTRIENT_KEYS:
        raw = request.args.get(key, 0)
        try:
            totals[key] = float(raw)
        except (TypeError, ValueError):
            raise BadRequest(f"'{key}' must be a number.", code="invalid_number") from None
        if totals[key] < 0:
            raise BadRequest(f"'{key}' must not be negative.", code="negative_value")
    return ok(meal_balance_score(totals))


@api_bp.errorhandler(ValidationError)
def _blueprint_validation_error(error: ValidationError):
    return jsonify(
        {"error": {"code": "validation_error", "message": error.message, "fields": error.fields}}
    ), 400
