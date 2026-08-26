"""Deterministic demo data.

Used by ``flask create-demo-user`` and by the browser tests.  The generated log
is deterministic (fixed seed, fixed food names, dates relative to today) so a
Selenium assertion about "yesterday's carbohydrate bar" is stable.
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, select

from .extensions import db
from .models import Food, MealEntry, User
from .services import user_service

DEMO_SEED = 20240815

DEMO_PROFILE = {
    "age": 29,
    "sex": "male",
    "height_cm": 175.0,
    "weight_kg": 74.0,
    "activity_level": "moderate",
    "goal_type": "maintain",
    "dietary_preference": "vegetarian",
}

DEMO_GOALS = {
    "calories": 2200,
    "carbs_g": 240,
    "protein_g": 110,
    "fat_g": 73,
    "sugar_g": 55,
    "fiber_g": 31,
    "sodium_mg": 2000,
}

# (food name, meal, quantity, unit) - names must exist in data/foods.csv.
DEMO_MEAL_PLAN: Dict[str, List[Tuple[str, float, str]]] = {
    "breakfast": [
        ("Idli, steamed", 2.0, "serving"),
        ("Sambar", 1.0, "serving"),
        ("Chai (tea with milk and sugar)", 1.0, "serving"),
        ("Banana, raw", 1.0, "serving"),
        ("Poha, cooked", 1.0, "serving"),
        ("Oats, rolled, dry", 1.0, "serving"),
        ("Egg, whole, hard-boiled", 2.0, "serving"),
    ],
    "lunch": [
        ("Chapati / roti (whole wheat)", 2.0, "serving"),
        ("Dal tadka (toor dal)", 1.0, "serving"),
        ("Rice, cooked, plain", 1.0, "serving"),
        ("Mixed vegetable curry", 1.0, "serving"),
        ("Cucumber raita", 1.0, "serving"),
        ("Palak paneer", 1.0, "serving"),
        ("Rajma curry", 1.0, "serving"),
    ],
    "dinner": [
        ("Chapati / roti (whole wheat)", 2.0, "serving"),
        ("Bhindi fry", 1.0, "serving"),
        ("Curd / plain yogurt, whole milk", 0.5, "serving"),
        ("Khichdi (rice and moong dal)", 1.0, "serving"),
        ("Chana masala (kala chana)", 1.0, "serving"),
        ("Baingan bharta", 1.0, "serving"),
    ],
    "snack": [
        ("Almonds", 1.0, "serving"),
        ("Apple, raw, with skin", 1.0, "serving"),
        ("Onion pakora (besan)", 1.0, "serving"),
        ("Murmura (puffed rice)", 1.0, "serving"),
        ("Sapota (chikoo)", 1.0, "serving"),
    ],
}


def _food_by_name(name: str) -> Optional[Food]:
    return db.session.scalar(
        select(Food).where(Food.owner_id.is_(None), func.lower(Food.name) == name.lower())
    )


def create_demo_data(
    email: str = "demo@glucotrack.test",
    password: str = "Demo1234",
    name: str = "Demo User",
    days: int = 7,
    reference_date: Optional[date] = None,
) -> str:
    """Create (or refresh) the demo account and log ``days`` days of meals."""
    today = reference_date or date.today()
    user = user_service.find_by_email(email)
    created = False
    if user is None:
        user = user_service.register_user({"name": name, "email": email, "password": password})
        created = True

    user_service.save_profile(user, DEMO_PROFILE)
    user_service.save_goals(user, DEMO_GOALS, source="custom")

    # Clear any previous demo log inside the window so re-running is idempotent.
    start = today - timedelta(days=days - 1)
    existing = db.session.execute(
        select(MealEntry).where(
            MealEntry.user_id == user.id,
            MealEntry.log_date >= start,
            MealEntry.log_date <= today,
        )
    ).scalars()
    for entry in existing:
        db.session.delete(entry)
    db.session.commit()

    rng = random.Random(DEMO_SEED)
    added, missing = 0, set()
    for offset in range(days):
        day = start + timedelta(days=offset)
        for meal, options in DEMO_MEAL_PLAN.items():
            # Two or three items per meal, one for snacks.
            take = 1 if meal == "snack" else rng.choice((2, 3))
            for food_name, quantity, unit in rng.sample(options, k=min(take, len(options))):
                food = _food_by_name(food_name)
                if food is None:
                    missing.add(food_name)
                    continue
                db.session.add(
                    MealEntry(
                        user_id=user.id,
                        food_id=food.id,
                        log_date=day,
                        meal_type=meal,
                        quantity=quantity,
                        unit=unit,
                    )
                )
                added += 1
    db.session.commit()

    lines = [
        f"demo account {'created' if created else 'refreshed'}: {email} / {password}",
        f"logged {added} entries across {days} days ending {today.isoformat()}",
    ]
    if missing:
        lines.append("missing foods (library not seeded?): " + ", ".join(sorted(missing)))
    return "\n".join(lines)


def ensure_demo_user(**kwargs) -> User:
    create_demo_data(**kwargs)
    user = user_service.find_by_email(kwargs.get("email", "demo@glucotrack.test"))
    assert user is not None
    return user
