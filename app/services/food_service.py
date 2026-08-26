"""Food search, food details and custom-food management.

Search visibility rule, applied in one place so it cannot drift: a user sees the
shared library (``owner_id IS NULL``) plus their own custom foods, and nothing
else.  Another user's custom food is invisible, not merely unreadable.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

from sqlalchemy import case, func, or_, select

from ..core.constants import FOOD_CATEGORIES, NUTRIENT_KEYS
from ..errors import Conflict, Forbidden, NotFound
from ..extensions import db
from ..models import Food, MealEntry

# Characters that mean something to SQL LIKE and must be neutralised so a search
# for "100%" is a literal search rather than a wildcard.
LIKE_ESCAPE_CHAR = "\\"


def escape_like(term: str) -> str:
    return (
        term.replace(LIKE_ESCAPE_CHAR, LIKE_ESCAPE_CHAR * 2)
        .replace("%", LIKE_ESCAPE_CHAR + "%")
        .replace("_", LIKE_ESCAPE_CHAR + "_")
    )


def visibility_filter(user_id: Optional[int]):
    """SQL predicate limiting foods to the library plus this user's own."""
    if user_id is None:
        return Food.owner_id.is_(None)
    return or_(Food.owner_id.is_(None), Food.owner_id == user_id)


def search_foods(
    user_id: Optional[int],
    query: str = "",
    category: str = "",
    scope: str = "all",
    page: int = 1,
    per_page: int = 20,
) -> Dict[str, Any]:
    """Paginated food search.

    Results are ranked so the most literal match wins: exact name, then
    name-starts-with, then name-contains, then category match - and alphabetical
    inside each rank so the order is stable and testable.
    """
    stmt = select(Food).where(visibility_filter(user_id))

    if scope == "custom":
        if user_id is None:
            return _empty_page(page, per_page)
        stmt = stmt.where(Food.owner_id == user_id)
    elif scope == "library":
        stmt = stmt.where(Food.owner_id.is_(None))

    if category:
        stmt = stmt.where(Food.category == category)

    term = (query or "").strip()
    if term:
        pattern = escape_like(term.lower())
        stmt = stmt.where(
            or_(
                func.lower(Food.name).like(f"%{pattern}%", escape=LIKE_ESCAPE_CHAR),
                func.lower(Food.category).like(f"%{pattern}%", escape=LIKE_ESCAPE_CHAR),
            )
        )
        rank = case(
            (func.lower(Food.name) == term.lower(), 0),
            (func.lower(Food.name).like(f"{pattern}%", escape=LIKE_ESCAPE_CHAR), 1),
            (func.lower(Food.name).like(f"%{pattern}%", escape=LIKE_ESCAPE_CHAR), 2),
            else_=3,
        )
        stmt = stmt.order_by(rank, Food.name.asc())
    else:
        stmt = stmt.order_by(Food.category.asc(), Food.name.asc())

    total = db.session.scalar(
        select(func.count()).select_from(stmt.order_by(None).subquery())
    ) or 0

    page = max(1, int(page))
    per_page = max(1, int(per_page))
    offset = (page - 1) * per_page
    items = list(db.session.execute(stmt.limit(per_page).offset(offset)).scalars())

    total_pages = max(1, (total + per_page - 1) // per_page)
    return {
        "items": items,
        "total": total,
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
        "has_prev": page > 1,
        "has_next": page < total_pages,
        "query": term,
        "category": category,
        "scope": scope,
    }


def _empty_page(page: int, per_page: int) -> Dict[str, Any]:
    return {
        "items": [],
        "total": 0,
        "page": page,
        "per_page": per_page,
        "total_pages": 1,
        "has_prev": False,
        "has_next": False,
        "query": "",
        "category": "",
        "scope": "custom",
    }


def get_visible_food(food_id: int, user_id: Optional[int]) -> Food:
    """Fetch a food this user is allowed to see, or raise 404.

    Another user's custom food raises 404 rather than 403 on purpose: a 403
    would confirm that the id exists, which is an information leak.
    """
    food = db.session.get(Food, food_id)
    if food is None:
        raise NotFound("That food could not be found.", code="food_not_found")
    if food.owner_id is not None and food.owner_id != user_id:
        raise NotFound("That food could not be found.", code="food_not_found")
    return food


def get_own_custom_food(food_id: int, user_id: int) -> Food:
    """Fetch a custom food for editing. Library foods are never editable."""
    food = get_visible_food(food_id, user_id)
    if food.owner_id is None:
        raise Forbidden(
            "Foods from the shared library cannot be edited or deleted.",
            code="library_food_immutable",
        )
    if food.owner_id != user_id:
        raise NotFound("That food could not be found.", code="food_not_found")
    return food


def count_custom_foods(user_id: int) -> int:
    return db.session.scalar(
        select(func.count()).select_from(Food).where(Food.owner_id == user_id)
    ) or 0


def create_custom_food(user_id: int, data: Mapping[str, Any], max_per_user: int = 200) -> Food:
    if count_custom_foods(user_id) >= max_per_user:
        raise Conflict(
            f"You have reached the limit of {max_per_user} custom foods.",
            code="custom_food_limit",
        )
    existing = db.session.scalar(
        select(Food).where(
            Food.owner_id == user_id, func.lower(Food.name) == str(data["name"]).lower()
        )
    )
    if existing is not None:
        raise Conflict(
            f"You already have a custom food called “{data['name']}”.",
            code="duplicate_food_name",
        )
    food = Food(
        name=data["name"],
        category=data.get("category") or "Other",
        source="custom",
        source_ref="Created by user",
        serving_description=data.get("serving_description") or "1 serving",
        serving_size_g=float(data["serving_size_g"]),
        owner_id=user_id,
        **{key: float(data[key]) for key in NUTRIENT_KEYS},
    )
    db.session.add(food)
    db.session.commit()
    return food


def update_custom_food(food: Food, data: Mapping[str, Any]) -> Food:
    clash = db.session.scalar(
        select(Food).where(
            Food.owner_id == food.owner_id,
            func.lower(Food.name) == str(data["name"]).lower(),
            Food.id != food.id,
        )
    )
    if clash is not None:
        raise Conflict(
            f"You already have a custom food called “{data['name']}”.",
            code="duplicate_food_name",
        )
    food.name = data["name"]
    food.category = data.get("category") or "Other"
    food.serving_description = data.get("serving_description") or "1 serving"
    food.serving_size_g = float(data["serving_size_g"])
    for key in NUTRIENT_KEYS:
        setattr(food, key, float(data[key]))
    db.session.commit()
    return food


def delete_custom_food(food: Food) -> None:
    """Delete a custom food, refusing while log entries still reference it.

    Deleting the food would silently rewrite history for those entries, so the
    user is told to remove the entries first.
    """
    in_use = db.session.scalar(
        select(func.count()).select_from(MealEntry).where(MealEntry.food_id == food.id)
    ) or 0
    if in_use:
        raise Conflict(
            f"“{food.name}” is used by {in_use} log "
            f"{'entry' if in_use == 1 else 'entries'}. Remove those entries first.",
            code="food_in_use",
        )
    db.session.delete(food)
    db.session.commit()


def available_categories(user_id: Optional[int]) -> List[str]:
    """Categories that actually contain at least one visible food."""
    rows = db.session.execute(
        select(Food.category).where(visibility_filter(user_id)).distinct()
    ).scalars()
    present = set(rows)
    return [category for category in FOOD_CATEGORIES if category in present]


def library_size() -> int:
    return db.session.scalar(
        select(func.count()).select_from(Food).where(Food.owner_id.is_(None))
    ) or 0


def sample_foods(limit: int = 8) -> List[Food]:
    """A few library foods, used for the empty state on the search page."""
    return list(
        db.session.execute(
            select(Food).where(Food.owner_id.is_(None)).order_by(Food.name.asc()).limit(limit)
        ).scalars()
    )
