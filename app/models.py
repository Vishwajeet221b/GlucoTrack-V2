"""Database models.

Nutrition is stored **per 100 g of edible portion** on every food row.  That one
convention removes an entire class of bug: there is exactly one basis, and every
per-serving or per-entry number is derived from it by the pure functions in
``app.core.nutrition``.

Ownership rules enforced at the model/schema level:
  * a ``Food`` with ``owner_id IS NULL`` is a shared library food, readable by
    everyone and editable by nobody;
  * a ``Food`` with an ``owner_id`` is a custom food, visible only to its owner;
  * every ``MealEntry`` belongs to exactly one user.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Dict, List, Optional

from flask_login import UserMixin
from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from werkzeug.security import check_password_hash, generate_password_hash

from .core.constants import NUTRIENT_KEYS
from .core.nutrition import quantity_to_grams, scale_per_100g
from .extensions import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class User(db.Model, UserMixin, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_disabled: Mapped[bool] = mapped_column(default=False, nullable=False)

    profile: Mapped[Optional["Profile"]] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    goal: Mapped[Optional["Goal"]] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    entries: Mapped[List["MealEntry"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    custom_foods: Mapped[List["Food"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan", passive_deletes=True
    )

    # --- authentication ---------------------------------------------------- #
    def set_password(self, password: str, method: Optional[str] = None) -> None:
        """Hash and store a password. The plaintext is never persisted."""
        if not password:
            raise ValueError("password must not be empty")
        if method:
            self.password_hash = generate_password_hash(password, method=method)
        else:
            self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        if not password or not self.password_hash:
            return False
        return check_password_hash(self.password_hash, password)

    # Flask-Login uses this to reject disabled accounts.
    @property
    def is_active(self) -> bool:  # type: ignore[override]
        return not self.is_disabled

    def to_dict(self) -> Dict[str, object]:
        """Public representation. Deliberately omits the password hash."""
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "has_profile": self.profile is not None,
            "has_goals": self.goal is not None,
        }

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<User {self.id} {self.email}>"


class Profile(db.Model, TimestampMixin):
    """Personal nutrition profile: the inputs to a goal recommendation."""

    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    age: Mapped[int] = mapped_column(Integer, nullable=False)
    sex: Mapped[str] = mapped_column(String(10), nullable=False)
    height_cm: Mapped[float] = mapped_column(Float, nullable=False)
    weight_kg: Mapped[float] = mapped_column(Float, nullable=False)
    activity_level: Mapped[str] = mapped_column(String(20), nullable=False)
    goal_type: Mapped[str] = mapped_column(String(20), nullable=False)
    dietary_preference: Mapped[str] = mapped_column(String(20), nullable=False, default="none")

    user: Mapped["User"] = relationship(back_populates="profile")

    __table_args__ = (
        CheckConstraint("age >= 13 AND age <= 120", name="ck_profile_age"),
        CheckConstraint("height_cm >= 90 AND height_cm <= 250", name="ck_profile_height"),
        CheckConstraint("weight_kg >= 25 AND weight_kg <= 400", name="ck_profile_weight"),
    )

    def to_dict(self) -> Dict[str, object]:
        return {
            "age": self.age,
            "sex": self.sex,
            "height_cm": self.height_cm,
            "weight_kg": self.weight_kg,
            "activity_level": self.activity_level,
            "goal_type": self.goal_type,
            "dietary_preference": self.dietary_preference,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class Goal(db.Model, TimestampMixin):
    """The seven daily nutrition targets for one user."""

    __tablename__ = "goals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    calories: Mapped[int] = mapped_column(Integer, nullable=False)
    carbs_g: Mapped[int] = mapped_column(Integer, nullable=False)
    protein_g: Mapped[int] = mapped_column(Integer, nullable=False)
    fat_g: Mapped[int] = mapped_column(Integer, nullable=False)
    sugar_g: Mapped[int] = mapped_column(Integer, nullable=False)
    fiber_g: Mapped[int] = mapped_column(Integer, nullable=False)
    sodium_mg: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="default")

    user: Mapped["User"] = relationship(back_populates="goal")

    __table_args__ = (
        CheckConstraint("calories >= 800 AND calories <= 6000", name="ck_goal_calories"),
        CheckConstraint("carbs_g >= 20 AND carbs_g <= 1000", name="ck_goal_carbs"),
        CheckConstraint("protein_g >= 10 AND protein_g <= 500", name="ck_goal_protein"),
        CheckConstraint("fat_g >= 10 AND fat_g <= 400", name="ck_goal_fat"),
        CheckConstraint("sugar_g >= 0 AND sugar_g <= 500", name="ck_goal_sugar"),
        CheckConstraint("fiber_g >= 5 AND fiber_g <= 200", name="ck_goal_fiber"),
        CheckConstraint("sodium_mg >= 200 AND sodium_mg <= 10000", name="ck_goal_sodium"),
    )

    def as_targets(self) -> Dict[str, float]:
        return {key: float(getattr(self, key)) for key in NUTRIENT_KEYS}

    def to_dict(self) -> Dict[str, object]:
        payload: Dict[str, object] = {key: getattr(self, key) for key in NUTRIENT_KEYS}
        payload["source"] = self.source
        payload["updated_at"] = self.updated_at.isoformat() if self.updated_at else None
        return payload


class Food(db.Model, TimestampMixin):
    """A food. All nutrient columns are **per 100 g of edible portion**."""

    __tablename__ = "foods"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    external_id: Mapped[Optional[str]] = mapped_column(String(120), unique=True, nullable=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="Other", index=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False, default="custom")
    source_ref: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)

    serving_description: Mapped[str] = mapped_column(String(60), nullable=False, default="1 serving")
    serving_size_g: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)

    calories: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    carbs_g: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    protein_g: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fat_g: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    sugar_g: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fiber_g: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    sodium_mg: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    owner_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    owner: Mapped[Optional["User"]] = relationship(back_populates="custom_foods")
    entries: Mapped[List["MealEntry"]] = relationship(back_populates="food")

    __table_args__ = (
        UniqueConstraint("owner_id", "name", name="uq_food_owner_name"),
        Index("ix_foods_category_name", "category", "name"),
        CheckConstraint("serving_size_g > 0 AND serving_size_g <= 2000", name="ck_food_serving_size"),
        CheckConstraint("calories >= 0 AND calories <= 900", name="ck_food_calories"),
        CheckConstraint("carbs_g >= 0 AND carbs_g <= 100", name="ck_food_carbs"),
        CheckConstraint("protein_g >= 0 AND protein_g <= 100", name="ck_food_protein"),
        CheckConstraint("fat_g >= 0 AND fat_g <= 100", name="ck_food_fat"),
        CheckConstraint("sugar_g >= 0 AND sugar_g <= 100", name="ck_food_sugar"),
        CheckConstraint("fiber_g >= 0 AND fiber_g <= 100", name="ck_food_fiber"),
        CheckConstraint("sodium_mg >= 0 AND sodium_mg <= 40000", name="ck_food_sodium"),
    )

    @property
    def is_custom(self) -> bool:
        return self.owner_id is not None

    @property
    def per_100g(self) -> Dict[str, float]:
        return {key: float(getattr(self, key)) for key in NUTRIENT_KEYS}

    @property
    def per_serving(self) -> Dict[str, float]:
        return scale_per_100g(self.per_100g, self.serving_size_g)

    def nutrition_for(self, quantity: float, unit: str) -> Dict[str, float]:
        grams = quantity_to_grams(quantity, unit, self.serving_size_g)
        return scale_per_100g(self.per_100g, grams)

    def to_dict(self, include_serving: bool = True) -> Dict[str, object]:
        payload: Dict[str, object] = {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "source": self.source,
            "source_ref": self.source_ref,
            "serving_description": self.serving_description,
            "serving_size_g": round(self.serving_size_g, 2),
            "is_custom": self.is_custom,
            "per_100g": {key: round(value, 2) for key, value in self.per_100g.items()},
        }
        if include_serving:
            payload["per_serving"] = self.per_serving
        return payload

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Food {self.id} {self.name!r}>"


class MealEntry(db.Model, TimestampMixin):
    """One food logged into one meal on one day."""

    __tablename__ = "meal_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    food_id: Mapped[int] = mapped_column(ForeignKey("foods.id"), nullable=False, index=True)
    log_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    meal_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(10), nullable=False, default="serving")
    note: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    user: Mapped["User"] = relationship(back_populates="entries")
    food: Mapped["Food"] = relationship(back_populates="entries")

    __table_args__ = (
        Index("ix_entry_user_date", "user_id", "log_date"),
        Index("ix_entry_user_date_meal", "user_id", "log_date", "meal_type"),
        CheckConstraint("quantity > 0", name="ck_entry_quantity_positive"),
        CheckConstraint("unit IN ('g', 'serving')", name="ck_entry_unit"),
        CheckConstraint(
            "meal_type IN ('breakfast', 'lunch', 'dinner', 'snack')", name="ck_entry_meal_type"
        ),
    )

    @property
    def grams(self) -> float:
        return quantity_to_grams(self.quantity, self.unit, self.food.serving_size_g)

    @property
    def nutrition(self) -> Dict[str, float]:
        return scale_per_100g(self.food.per_100g, self.grams)

    @property
    def nutrition_exact(self) -> Dict[str, float]:
        """Unrounded nutrition, for aggregation. Round once at the end instead."""
        return scale_per_100g(self.food.per_100g, self.grams, ndigits=None)

    def quantity_label(self) -> str:
        amount = self.quantity
        rendered = f"{amount:g}"
        if self.unit == "g":
            return f"{rendered} g"
        plural = "" if amount == 1 else "s"
        return f"{rendered} serving{plural} ({self.food.serving_description})"

    def to_dict(self) -> Dict[str, object]:
        return {
            "id": self.id,
            "food_id": self.food_id,
            "food_name": self.food.name,
            "food_category": self.food.category,
            "serving_description": self.food.serving_description,
            "serving_size_g": round(self.food.serving_size_g, 2),
            "log_date": self.log_date.isoformat(),
            "meal_type": self.meal_type,
            "quantity": self.quantity,
            "unit": self.unit,
            "quantity_label": self.quantity_label(),
            "grams": round(self.grams, 2),
            "note": self.note,
            "nutrition": self.nutrition,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<MealEntry {self.id} user={self.user_id} {self.meal_type} {self.log_date}>"


class LoginAttempt(db.Model):
    """Failed sign-in attempts, used by the login throttle.

    Stored in the database rather than in process memory so the protection
    survives a restart and works with more than one worker process.
    """

    __tablename__ = "login_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    identifier: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    attempted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)
    remote_addr: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    __table_args__ = (Index("ix_login_attempt_id_time", "identifier", "attempted_at"),)


__all__ = ["User", "Profile", "Goal", "Food", "MealEntry", "LoginAttempt", "utcnow", "func"]
