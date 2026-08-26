"""Registration, authentication, profile and goal persistence."""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

from flask import current_app
from sqlalchemy import func, select

from ..core.goals import DEFAULT_GOALS, GoalCalculationError, body_mass_index, recommend_goals
from ..errors import BadRequest, Conflict, Unauthorized
from ..extensions import db
from ..models import Goal, Profile, User


def find_by_email(email: str) -> Optional[User]:
    if not email:
        return None
    return db.session.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))


def register_user(data: Mapping[str, Any]) -> User:
    email = str(data["email"]).strip().lower()
    if find_by_email(email) is not None:
        raise Conflict(
            "An account with that email address already exists.", code="email_already_registered"
        )
    user = User(email=email, name=str(data["name"]).strip())
    user.set_password(str(data["password"]), method=current_app.config.get("PASSWORD_HASH_METHOD"))
    db.session.add(user)
    db.session.flush()
    # A brand-new account gets a sensible default goal set immediately, so the
    # dashboard and the carbohydrate budget work before the profile is filled in.
    db.session.add(Goal(user_id=user.id, source="default", **DEFAULT_GOALS))
    db.session.commit()
    return user


def authenticate(email: str, password: str) -> User:
    """Verify credentials.

    The same message is returned whether the email is unknown or the password is
    wrong, so the response cannot be used to enumerate registered accounts.
    """
    user = find_by_email(email)
    generic = "Email address or password is incorrect."
    if user is None or not user.check_password(password):
        raise Unauthorized(generic, code="invalid_credentials")
    if user.is_disabled:
        raise Unauthorized("This account has been disabled.", code="account_disabled")
    return user


def change_password(user: User, current_password: str, new_password: str) -> None:
    if not user.check_password(current_password):
        raise Unauthorized("Your current password is incorrect.", code="invalid_credentials")
    user.set_password(new_password, method=current_app.config.get("PASSWORD_HASH_METHOD"))
    db.session.commit()


def save_profile(user: User, data: Mapping[str, Any]) -> Profile:
    profile = user.profile
    if profile is None:
        profile = Profile(user_id=user.id)
        db.session.add(profile)
    for field in (
        "age",
        "sex",
        "height_cm",
        "weight_kg",
        "activity_level",
        "goal_type",
        "dietary_preference",
    ):
        if data.get(field) is not None:
            setattr(profile, field, data[field])
    db.session.commit()
    db.session.refresh(user)
    return profile


def save_goals(user: User, data: Mapping[str, Any], source: str = "custom") -> Goal:
    goal = user.goal
    if goal is None:
        goal = Goal(user_id=user.id)
        db.session.add(goal)
    for field in ("calories", "carbs_g", "protein_g", "fat_g", "sugar_g", "fiber_g", "sodium_mg"):
        goal_value = data.get(field)
        if goal_value is not None:
            setattr(goal, field, int(goal_value))
    goal.source = source
    db.session.commit()
    db.session.refresh(user)
    return goal


def suggest_goals(user: User) -> Dict[str, Any]:
    if user.profile is None:
        raise BadRequest(
            "Fill in your nutrition profile first so goals can be calculated from it.",
            code="profile_required",
        )
    try:
        return recommend_goals(user.profile.to_dict())
    except GoalCalculationError as error:
        raise BadRequest(str(error), code="profile_incomplete") from error


def profile_summary(user: User) -> Optional[Dict[str, Any]]:
    if user.profile is None:
        return None
    summary = user.profile.to_dict()
    summary.update(body_mass_index(user.profile.weight_kg, user.profile.height_cm))
    return summary
