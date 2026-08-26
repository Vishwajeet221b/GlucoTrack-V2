"""HTML authentication pages: register, sign in, sign out, change password."""

from __future__ import annotations

from urllib.parse import urlparse

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user

from ..core.validation import (
    ValidationError,
    validate_login,
    validate_password_change,
    validate_registration,
)
from ..errors import ApiError
from ..services import user_service

auth_bp = Blueprint("auth", __name__)


def _safe_next(target: str | None) -> str:
    """Only allow same-site redirects, so ``?next=`` cannot be used for phishing."""
    default = url_for("pages.dashboard")
    if not target:
        return default
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc:
        return default
    if not target.startswith("/"):
        return default
    return target


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("pages.dashboard"))

    form = {"name": "", "email": ""}
    errors: dict[str, str] = {}

    if request.method == "POST":
        form["name"] = request.form.get("name", "")
        form["email"] = request.form.get("email", "")
        try:
            data = validate_registration(request.form)
            user = user_service.register_user(data)
            login_user(user)
            flash(
                "Welcome to GlucoTrack. Your daily goals are set to sensible defaults - "
                "fill in your profile to tailor them.",
                "success",
            )
            return redirect(url_for("pages.profile"))
        except ValidationError as error:
            errors = error.by_field()
        except ApiError as error:
            errors = {"email": error.message}

    return render_template("auth/register.html", form=form, errors=errors), (
        400 if errors else 200
    )


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("pages.dashboard"))

    form = {"email": ""}
    errors: dict[str, str] = {}
    status = 200

    if request.method == "POST":
        form["email"] = request.form.get("email", "")
        throttle = current_app.extensions["login_throttle"]
        identifier = form["email"].strip().lower()
        decision = throttle.check(identifier)
        if not decision.allowed:
            errors = {"__all__": decision.message}
            status = 429
        else:
            try:
                data = validate_login(request.form)
                user = user_service.authenticate(data["email"], data["password"])
                throttle.clear(identifier)
                login_user(user, remember=bool(request.form.get("remember")))
                return redirect(_safe_next(request.args.get("next")))
            except ValidationError as error:
                errors = error.by_field()
                status = 400
            except ApiError as error:
                throttle.record_failure(identifier, request.remote_addr)
                errors = {"__all__": error.message}
                status = 401

    return render_template("auth/login.html", form=form, errors=errors), status


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("pages.landing"))


@auth_bp.route("/account/password", methods=["GET", "POST"])
@login_required
def change_password():
    errors: dict[str, str] = {}
    status = 200
    if request.method == "POST":
        try:
            data = validate_password_change(request.form)
            user_service.change_password(
                current_user, data["current_password"], data["new_password"]
            )
            flash("Your password has been changed.", "success")
            return redirect(url_for("pages.profile"))
        except ValidationError as error:
            errors = error.by_field()
            status = 400
        except ApiError as error:
            errors = {"current_password": error.message}
            status = 400
    return render_template("auth/change_password.html", errors=errors), status
