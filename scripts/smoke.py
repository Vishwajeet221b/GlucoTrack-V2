#!/usr/bin/env python3
"""End-to-end smoke check using Flask's test client.

Walks the whole application the way a user would - register, set a profile and
goals, search, log food, edit, delete, view history - and prints a pass/fail
line for each step. Run it after any change:

    python scripts/smoke.py
"""

from __future__ import annotations

import os
import re
import sys
import uuid
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402

CSRF_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')

PASSED = 0
FAILED = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print(f"  ok    {label}")
    else:
        FAILED += 1
        print(f"  FAIL  {label} {detail}")


def token(client, path: str) -> str:
    html = client.get(path).get_data(as_text=True)
    match = CSRF_RE.search(html)
    return match.group(1) if match else ""


def main() -> int:
    app = create_app("development", WTF_CSRF_ENABLED=True)
    with app.app_context():
        db.create_all()
        from app.services import food_service, seed_service

        if food_service.library_size() == 0:
            seed_service.seed_foods(app.config["FOODS_CSV_PATH"])

    client = app.test_client()
    email = f"smoke-{uuid.uuid4().hex[:10]}@example.com"
    today = date.today().isoformat()
    yesterday = (date.today() - timedelta(days=1)).isoformat()

    print("public pages")
    for path in ("/", "/login", "/register", "/about", "/robots.txt"):
        check(f"GET {path}", client.get(path).status_code == 200)
    check("GET /api/v1/health", client.get("/api/v1/health").status_code == 200)
    check("protected page redirects when signed out", client.get("/dashboard").status_code == 302)
    check("protected API returns 401 when signed out", client.get("/api/v1/dashboard").status_code == 401)

    print("registration")
    csrf = token(client, "/register")
    response = client.post(
        "/register",
        data={
            "csrf_token": csrf,
            "name": "Smoke Tester",
            "email": email,
            "password": "Passw0rd123",
            "confirm_password": "Passw0rd123",
        },
        follow_redirects=True,
    )
    check("register + auto sign-in", response.status_code == 200 and b"profile-heading" in response.data)
    check("duplicate email rejected", _duplicate_rejected(app, email))

    print("profile and goals")
    csrf = token(client, "/profile")
    response = client.post(
        "/profile",
        data={
            "csrf_token": csrf,
            "age": 28,
            "sex": "female",
            "height_cm": 165,
            "weight_kg": 62,
            "activity_level": "moderate",
            "goal_type": "maintain",
            "dietary_preference": "vegetarian",
        },
        follow_redirects=True,
    )
    check("save profile", b"BMI" in response.data, f"status={response.status_code}")
    suggestion = client.get("/api/v1/goals/suggest").get_json()
    check("goal suggestion produced", bool(suggestion and suggestion["data"]["goals"]["calories"] > 1200))

    csrf = token(client, "/profile")
    response = client.post(
        "/goals",
        data={
            "csrf_token": csrf,
            "calories": 2000,
            "carbs_g": 200,
            "protein_g": 100,
            "fat_g": 70,
            "sugar_g": 45,
            "fiber_g": 28,
            "sodium_mg": 2000,
        },
        follow_redirects=True,
    )
    check("save goals", response.status_code == 200)
    goals = client.get("/api/v1/goals").get_json()["data"]["goals"]
    check("goals persisted", goals["carbs_g"] == 200, str(goals))

    print("invalid goals rejected")
    csrf = token(client, "/profile")
    response = client.post(
        "/goals",
        data={
            "csrf_token": csrf,
            "calories": 100,
            "carbs_g": 200,
            "protein_g": 100,
            "fat_g": 70,
            "sugar_g": 45,
            "fiber_g": 28,
            "sodium_mg": 2000,
        },
    )
    check("calorie goal below bound rejected", response.status_code == 400)

    print("food search")
    payload = client.get("/api/v1/foods?q=roti").get_json()["data"]
    check("search returns matches", payload["pagination"]["total"] > 0, str(payload["pagination"]))
    food_id = payload["items"][0]["id"]
    check("food detail page", client.get(f"/foods/{food_id}").status_code == 200)
    preview = client.get(f"/api/v1/foods/{food_id}/preview?quantity=2&unit=serving").get_json()["data"]
    check("preview scales with quantity", preview["grams"] > 0, str(preview["grams"]))
    check(
        "search with SQL metacharacters is safe",
        client.get("/api/v1/foods?q=%27%29%3B+DROP+TABLE+foods%3B--").status_code == 200,
    )
    check("empty search result set handled", client.get("/api/v1/foods?q=zzzzzznotafood").get_json()["data"]["pagination"]["total"] == 0)

    print("logging meals")
    dal = client.get("/api/v1/foods?q=dal tadka").get_json()["data"]["items"][0]["id"]
    roti = client.get("/api/v1/foods?q=chapati").get_json()["data"]["items"][0]["id"]
    created = []
    for food, meal, quantity, unit, day in (
        (roti, "lunch", 2, "serving", today),
        (dal, "lunch", 1, "serving", today),
        (roti, "dinner", 1, "serving", yesterday),
    ):
        response = client.post(
            "/api/v1/entries",
            json={"food_id": food, "meal_type": meal, "quantity": quantity, "unit": unit, "log_date": day},
            headers={"X-CSRFToken": token(client, "/dashboard")},
        )
        check(f"log {quantity} x food {food} to {meal}", response.status_code == 201, response.get_data(as_text=True)[:160])
        if response.status_code == 201:
            created.append(response.get_json()["data"]["entry"]["id"])

    dashboard = client.get(f"/api/v1/dashboard?date={today}").get_json()["data"]
    check("dashboard totals non-zero", dashboard["totals"]["calories"] > 0)
    check("carb budget present", dashboard["carb_budget"] is not None)
    check(
        "carb percent matches totals",
        abs(dashboard["carb_budget"]["percent_used"] - round(dashboard["totals"]["carbs_g"] / 200 * 100, 1)) < 0.11,
        str(dashboard["carb_budget"]),
    )
    check("day balance score in range", 0 <= (dashboard["day_balance"]["score"] or 0) <= 100)
    check("dashboard page renders", b"carb-gauge" in client.get(f"/dashboard?date={today}").data)

    print("editing and deleting")
    entry_id = created[0]
    response = client.put(
        f"/api/v1/entries/{entry_id}",
        json={"meal_type": "breakfast", "quantity": 3, "unit": "serving", "log_date": today},
        headers={"X-CSRFToken": token(client, "/dashboard")},
    )
    check("edit entry", response.status_code == 200 and response.get_json()["data"]["entry"]["quantity"] == 3)
    response = client.delete(
        f"/api/v1/entries/{created[-1]}", headers={"X-CSRFToken": token(client, "/dashboard")}
    )
    check("delete entry", response.status_code == 200)
    check("deleted entry now 404", client.get(f"/api/v1/entries/{created[-1]}").status_code == 404)

    print("negative cases")
    csrf_header = {"X-CSRFToken": token(client, "/dashboard")}
    cases = [
        ("zero quantity", {"food_id": roti, "meal_type": "lunch", "quantity": 0, "unit": "serving", "log_date": today}),
        ("negative quantity", {"food_id": roti, "meal_type": "lunch", "quantity": -5, "unit": "serving", "log_date": today}),
        ("bad meal type", {"food_id": roti, "meal_type": "brunch", "quantity": 1, "unit": "serving", "log_date": today}),
        ("bad unit", {"food_id": roti, "meal_type": "lunch", "quantity": 1, "unit": "cups", "log_date": today}),
        ("future date", {"food_id": roti, "meal_type": "lunch", "quantity": 1, "unit": "serving",
                          "log_date": (date.today() + timedelta(days=1)).isoformat()}),
        ("missing food", {"food_id": 999999, "meal_type": "lunch", "quantity": 1, "unit": "serving", "log_date": today}),
        ("quantity over limit", {"food_id": roti, "meal_type": "lunch", "quantity": 6000, "unit": "g", "log_date": today}),
    ]
    for label, body in cases:
        response = client.post("/api/v1/entries", json=body, headers=csrf_header)
        check(f"rejects {label}", response.status_code in (400, 404), f"got {response.status_code}")

    print("custom foods")
    response = client.post(
        "/api/v1/foods",
        json={
            "name": "Smoke Test Laddoo",
            "category": "Indian Dishes",
            "serving_description": "1 piece",
            "serving_size_g": 35,
            "calories": 420,
            "carbs_g": 55,
            "protein_g": 7,
            "fat_g": 19,
            "sugar_g": 35,
            "fiber_g": 3,
            "sodium_mg": 40,
        },
        headers=csrf_header,
    )
    check("create custom food", response.status_code == 201, response.get_data(as_text=True)[:200])
    custom_id = response.get_json()["data"]["food"]["id"] if response.status_code == 201 else None
    response = client.post(
        "/api/v1/foods",
        json={
            "name": "Impossible Food",
            "serving_size_g": 100,
            "calories": 500,
            "carbs_g": 80,
            "protein_g": 40,
            "fat_g": 40,
            "sugar_g": 10,
            "fiber_g": 5,
            "sodium_mg": 10,
        },
        headers=csrf_header,
    )
    check("rejects macros over 100 g per 100 g", response.status_code == 400)
    if custom_id:
        check(
            "custom food appears in own search",
            any(item["id"] == custom_id for item in client.get("/api/v1/foods?scope=custom").get_json()["data"]["items"]),
        )
        check(
            "delete custom food",
            client.delete(f"/api/v1/foods/{custom_id}", headers=csrf_header).status_code == 200,
        )

    print("history")
    history = client.get("/api/v1/history?days=7").get_json()["data"]
    check("history has 7 days", len(history["series"]) == 7, str(len(history["series"])))
    check("history page renders", b"history-table" in client.get("/history").data)

    print("authorisation")
    other = app.test_client()
    other_email = f"other-{uuid.uuid4().hex[:8]}@example.com"
    csrf = token(other, "/register")
    other.post(
        "/register",
        data={"csrf_token": csrf, "name": "Other User", "email": other_email,
              "password": "Passw0rd123", "confirm_password": "Passw0rd123"},
        follow_redirects=True,
    )
    check("other user cannot read the entry", other.get(f"/api/v1/entries/{entry_id}").status_code == 404)
    check(
        "other user cannot delete the entry",
        other.delete(f"/api/v1/entries/{entry_id}", headers={"X-CSRFToken": token(other, "/dashboard")}).status_code == 404,
    )
    check("other user sees an empty dashboard",
          other.get("/api/v1/dashboard").get_json()["data"]["entry_count"] == 0)

    print("csrf and headers")
    response = client.post("/api/v1/entries", json={"food_id": roti, "meal_type": "lunch", "quantity": 1,
                                                    "unit": "serving", "log_date": today})
    check("state-changing request without CSRF token is rejected", response.status_code == 400,
          f"got {response.status_code}")
    headers = client.get("/dashboard").headers
    for header in ("X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy", "Content-Security-Policy"):
        check(f"header {header} present", header in headers)

    print("sign out")
    response = client.post("/logout", data={"csrf_token": token(client, "/dashboard")}, follow_redirects=True)
    check("sign out", response.status_code == 200)
    check("dashboard protected after sign out", client.get("/dashboard").status_code == 302)

    print()
    print(f"{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


def _duplicate_rejected(app, email: str) -> bool:
    fresh = app.test_client()
    csrf = token(fresh, "/register")
    response = fresh.post(
        "/register",
        data={"csrf_token": csrf, "name": "Copy Cat", "email": email,
              "password": "Passw0rd123", "confirm_password": "Passw0rd123"},
    )
    return response.status_code == 400


if __name__ == "__main__":
    raise SystemExit(main())
