"""Server-rendered pages.

Every mutation has a plain HTML form endpoint that redirects on success
(POST-redirect-GET).  The JavaScript layer calls the JSON API for the
interactive parts, but nothing in the application *requires* JavaScript, which
keeps the browser tests deterministic and the app usable without it.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from ..core.constants import HISTORY_WINDOW_DAYS, MEAL_TYPES, NUTRIENT_KEYS
from ..core.goals import DEFAULT_GOALS
from ..core.scoring import meal_balance_score
from ..core.validation import (
    MAX_BACKDATE_DAYS,
    ValidationError,
    energy_consistency_warning,
    validate_custom_food,
    validate_entry,
    validate_entry_update,
    validate_goals,
    validate_profile,
    validate_search,
)
from ..errors import ApiError
from ..services import dashboard_service, entry_service, food_service, user_service

pages_bp = Blueprint("pages", __name__)


def _requested_date(param: str = "date") -> date:
    raw = request.args.get(param)
    if not raw:
        return date.today()
    try:
        parsed = datetime.strptime(raw.strip(), "%Y-%m-%d").date()
    except ValueError:
        flash("That date could not be read, so today is shown instead.", "warning")
        return date.today()
    today = date.today()
    if parsed > today:
        flash("You cannot view a future date, so today is shown instead.", "warning")
        return today
    if parsed < today - timedelta(days=MAX_BACKDATE_DAYS):
        flash("That date is too far in the past, so today is shown instead.", "warning")
        return today
    return parsed


@pages_bp.get("/")
def landing():
    if current_user.is_authenticated:
        return redirect(url_for("pages.dashboard"))
    return render_template("landing.html", library_size=food_service.library_size())


@pages_bp.get("/dashboard")
@login_required
def dashboard():
    day = _requested_date()
    payload = dashboard_service.build_day(current_user, day)
    return render_template(
        "dashboard.html",
        day=payload,
        selected_date=day,
        prev_date=(day - timedelta(days=1)).isoformat(),
        next_date=(day + timedelta(days=1)).isoformat() if day < date.today() else None,
        today=date.today().isoformat(),
        meal_types=MEAL_TYPES,
        nutrient_keys=NUTRIENT_KEYS,
        total_entries=entry_service.total_entry_count(current_user.id),
        library_size=food_service.library_size(),
    )


@pages_bp.get("/history")
@login_required
def history():
    end = _requested_date("end")
    try:
        days = int(request.args.get("days", HISTORY_WINDOW_DAYS))
    except (TypeError, ValueError):
        days = HISTORY_WINDOW_DAYS
    days = max(1, min(30, days))
    payload = dashboard_service.build_history(current_user, end, days)
    return render_template(
        "history.html",
        history=payload,
        end_date=end,
        days=days,
        prev_window=(end - timedelta(days=days)).isoformat(),
        next_window=(
            min(date.today(), end + timedelta(days=days)).isoformat() if end < date.today() else None
        ),
        today=date.today().isoformat(),
    )


# --------------------------------------------------------------------------- #
# Food search and details
# --------------------------------------------------------------------------- #
@pages_bp.get("/foods")
@login_required
def foods():
    params = validate_search(request.args)
    result = food_service.search_foods(
        current_user.id,
        query=params["q"],
        category=params["category"],
        scope=params["scope"],
        page=params["page"],
        per_page=params["per_page"],
    )
    return render_template(
        "foods.html",
        result=result,
        params=params,
        categories=food_service.available_categories(current_user.id),
        custom_count=food_service.count_custom_foods(current_user.id),
        library_size=food_service.library_size(),
        samples=food_service.sample_foods() if not params["q"] and not params["category"] else [],
        today=date.today().isoformat(),
        meal_types=MEAL_TYPES,
    )


@pages_bp.get("/foods/<int:food_id>")
@login_required
def food_detail(food_id: int):
    food = food_service.get_visible_food(food_id, current_user.id)
    return render_template(
        "food_detail.html",
        food=food,
        balance=meal_balance_score(food.per_serving),
        today=date.today().isoformat(),
        meal_types=MEAL_TYPES,
    )


@pages_bp.route("/foods/new", methods=["GET", "POST"])
@login_required
def new_food():
    form = {key: "" for key in ("name", "category", "serving_description", "serving_size_g")}
    form.update({key: "" for key in NUTRIENT_KEYS})
    errors: dict[str, str] = {}
    status = 200

    if request.method == "POST":
        form.update({key: request.form.get(key, "") for key in form})
        try:
            data = validate_custom_food(request.form)
            food = food_service.create_custom_food(current_user.id, data)
            warning = energy_consistency_warning(data)
            if warning:
                flash(warning, "warning")
            flash(f"“{food.name}” was added to your custom foods.", "success")
            return redirect(url_for("pages.food_detail", food_id=food.id))
        except ValidationError as error:
            errors = error.by_field()
            status = 400
        except ApiError as error:
            errors = {"name": error.message}
            status = 400

    return render_template("food_form.html", form=form, errors=errors, food=None), status


@pages_bp.route("/foods/<int:food_id>/edit", methods=["GET", "POST"])
@login_required
def edit_food(food_id: int):
    food = food_service.get_own_custom_food(food_id, current_user.id)
    errors: dict[str, str] = {}
    status = 200
    form = {
        "name": food.name,
        "category": food.category,
        "serving_description": food.serving_description,
        "serving_size_g": food.serving_size_g,
        **{key: getattr(food, key) for key in NUTRIENT_KEYS},
    }

    if request.method == "POST":
        form.update({key: request.form.get(key, "") for key in form})
        try:
            data = validate_custom_food(request.form)
            food = food_service.update_custom_food(food, data)
            flash(f"“{food.name}” was updated.", "success")
            return redirect(url_for("pages.food_detail", food_id=food.id))
        except ValidationError as error:
            errors = error.by_field()
            status = 400
        except ApiError as error:
            errors = {"name": error.message}
            status = 400

    return render_template("food_form.html", form=form, errors=errors, food=food), status


@pages_bp.post("/foods/<int:food_id>/delete")
@login_required
def delete_food(food_id: int):
    food = food_service.get_own_custom_food(food_id, current_user.id)
    name = food.name
    try:
        food_service.delete_custom_food(food)
        flash(f"“{name}” was deleted.", "success")
    except ApiError as error:
        flash(error.message, "error")
        return redirect(url_for("pages.food_detail", food_id=food_id))
    return redirect(url_for("pages.foods", scope="custom"))


# --------------------------------------------------------------------------- #
# Meal entries (HTML form endpoints)
# --------------------------------------------------------------------------- #
@pages_bp.post("/entries")
@login_required
def create_entry():
    return_date = request.form.get("log_date") or date.today().isoformat()
    try:
        data = validate_entry(request.form)
        entry = entry_service.create_entry(current_user.id, data)
        return_date = entry.log_date.isoformat()
        flash(f"Added {entry.food.name} to {entry.meal_type}.", "success")
    except ValidationError as error:
        flash(error.first_message(), "error")
    except ApiError as error:
        flash(error.message, "error")
    return redirect(url_for("pages.dashboard", date=return_date))


@pages_bp.route("/entries/<int:entry_id>/edit", methods=["GET", "POST"])
@login_required
def edit_entry(entry_id: int):
    entry = entry_service.get_own_entry(entry_id, current_user.id)
    errors: dict[str, str] = {}
    status = 200
    if request.method == "POST":
        try:
            data = validate_entry_update(request.form)
            entry = entry_service.update_entry(entry, data)
            flash("Entry updated.", "success")
            return redirect(url_for("pages.dashboard", date=entry.log_date.isoformat()))
        except ValidationError as error:
            errors = error.by_field()
            status = 400
        except ApiError as error:
            errors = {"quantity": error.message}
            status = 400
    return render_template("entry_form.html", entry=entry, errors=errors, meal_types=MEAL_TYPES), status


@pages_bp.post("/entries/<int:entry_id>/delete")
@login_required
def delete_entry(entry_id: int):
    entry = entry_service.get_own_entry(entry_id, current_user.id)
    day = entry.log_date.isoformat()
    name = entry.food.name
    entry_service.delete_entry(entry)
    flash(f"Removed {name} from your log.", "success")
    return redirect(url_for("pages.dashboard", date=day))


# --------------------------------------------------------------------------- #
# Profile and goals
# --------------------------------------------------------------------------- #
@pages_bp.get("/profile")
@login_required
def profile():
    goal = current_user.goal
    suggestion = None
    if current_user.profile is not None:
        try:
            suggestion = user_service.suggest_goals(current_user)
        except ApiError:
            suggestion = None
    return render_template(
        "profile.html",
        profile=user_service.profile_summary(current_user),
        goal=goal,
        goal_values=goal.to_dict() if goal else DEFAULT_GOALS,
        suggestion=suggestion,
        errors={},
    )


@pages_bp.post("/profile")
@login_required
def save_profile():
    try:
        data = validate_profile(request.form)
        user_service.save_profile(current_user, data)
        flash("Your profile has been saved.", "success")
        return redirect(url_for("pages.profile"))
    except ValidationError as error:
        goal = current_user.goal
        return (
            render_template(
                "profile.html",
                profile={key: request.form.get(key) for key in request.form},
                goal=goal,
                goal_values=goal.to_dict() if goal else DEFAULT_GOALS,
                suggestion=None,
                errors=error.by_field(),
            ),
            400,
        )


@pages_bp.post("/goals")
@login_required
def save_goals():
    try:
        data = validate_goals(request.form)
        user_service.save_goals(current_user, data, source="custom")
        flash("Your daily goals have been updated.", "success")
        return redirect(url_for("pages.profile"))
    except ValidationError as error:
        return (
            render_template(
                "profile.html",
                profile=user_service.profile_summary(current_user),
                goal=current_user.goal,
                goal_values={key: request.form.get(key) for key in request.form},
                suggestion=None,
                errors=error.by_field(),
            ),
            400,
        )


@pages_bp.post("/goals/apply-suggestion")
@login_required
def apply_suggested_goals():
    try:
        suggestion = user_service.suggest_goals(current_user)
        user_service.save_goals(current_user, suggestion["goals"], source="recommended")
        flash("Your goals were set from your profile.", "success")
    except ApiError as error:
        flash(error.message, "error")
    return redirect(url_for("pages.profile"))


@pages_bp.get("/about")
def about():
    """How the carbohydrate budget and the balance score are calculated."""
    from ..core import scoring

    return render_template(
        "about.html",
        scoring=scoring,
        library_size=food_service.library_size(),
    )


@pages_bp.get("/robots.txt")
def robots():
    return "User-agent: *\nDisallow: /\n", 200, {"Content-Type": "text/plain"}
