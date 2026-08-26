"""Service layer: the only place that talks to both the database and the core.

Blueprints handle HTTP; services handle "what should happen"; ``app.core``
handles "what does the maths say".  Keeping those apart is what lets the same
behaviour be exercised through the API, through the HTML pages and through
direct function calls in tests.
"""

from . import dashboard_service, entry_service, food_service, seed_service, user_service  # noqa: F401

__all__ = [
    "dashboard_service",
    "entry_service",
    "food_service",
    "seed_service",
    "user_service",
]
