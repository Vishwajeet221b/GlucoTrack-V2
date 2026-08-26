"""Error types and handlers.

Two response shapes, chosen by path:

  * ``/api/...``  ->  ``{"error": {"code", "message", "fields"}}`` with the
    matching HTTP status.
  * everything else  ->  a rendered error page.

Keeping the shape consistent is what lets the negative-path tests assert on
``code`` rather than scraping prose out of HTML.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from .core.nutrition import NutritionCalculationError
from .core.validation import ValidationError


class ApiError(Exception):
    """An application error with an HTTP status, a stable code and a message."""

    status_code = 400
    code = "bad_request"

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        code: Optional[str] = None,
        fields: Optional[List[Dict[str, str]]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code
        self.fields = fields or []

    def to_payload(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"code": self.code, "message": self.message}
        if self.fields:
            payload["fields"] = self.fields
        return payload


class BadRequest(ApiError):
    status_code, code = 400, "bad_request"


class Unauthorized(ApiError):
    status_code, code = 401, "unauthorized"


class Forbidden(ApiError):
    status_code, code = 403, "forbidden"


class NotFound(ApiError):
    status_code, code = 404, "not_found"


class Conflict(ApiError):
    status_code, code = 409, "conflict"


class TooManyRequests(ApiError):
    status_code, code = 429, "too_many_requests"


def wants_json() -> bool:
    if request.path.startswith("/api/"):
        return True
    accept = request.accept_mimetypes
    return accept.best == "application/json" and accept["application/json"] > accept["text/html"]


def _json_error(code: str, message: str, status: int, fields: Optional[List[Dict[str, str]]] = None):
    payload: Dict[str, Any] = {"code": code, "message": message}
    if fields:
        payload["fields"] = fields
    return jsonify({"error": payload}), status


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ApiError)
    def _handle_api_error(error: ApiError):
        if wants_json():
            return _json_error(error.code, error.message, error.status_code, error.fields)
        template = f"errors/{error.status_code}.html"
        try:
            return render_template(template, message=error.message), error.status_code
        except Exception:
            return render_template("errors/generic.html", message=error.message,
                                   status_code=error.status_code), error.status_code

    @app.errorhandler(ValidationError)
    def _handle_validation_error(error: ValidationError):
        if wants_json():
            return _json_error("validation_error", error.message, 400, error.fields)
        return render_template("errors/400.html", message=error.first_message()), 400

    @app.errorhandler(NutritionCalculationError)
    def _handle_calculation_error(error: NutritionCalculationError):
        if wants_json():
            return _json_error(f"calculation_{error.code}", error.message, 400)
        return render_template("errors/400.html", message=error.message), 400

    @app.errorhandler(HTTPException)
    def _handle_http_exception(error: HTTPException):
        status = error.code or 500
        code = (error.name or "error").lower().replace(" ", "_")
        message = error.description or "Something went wrong."
        if wants_json():
            return _json_error(code, message, status)
        template = f"errors/{status}.html"
        try:
            return render_template(template, message=message), status
        except Exception:
            return render_template("errors/generic.html", message=message, status_code=status), status

    @app.errorhandler(Exception)
    def _handle_unexpected(error: Exception):  # pragma: no cover - safety net
        app.logger.exception("unhandled error: %s", error)
        if wants_json():
            return _json_error("internal_error", "An unexpected error occurred.", 500)
        return render_template("errors/500.html", message="An unexpected error occurred."), 500
