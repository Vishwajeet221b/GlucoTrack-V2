# JSON API reference

Base path: `/api/v1`

The API is the same code path the web interface uses. Anything the pages can do,
the API can do, and both go through the same validators and services.

---

## Conventions

**Success** — always wrapped in `data`:

```json
{ "data": { "…": "…" } }
```

`200 OK`, or `201 Created` for a successful create.

**Failure** — always wrapped in `error`:

```json
{
  "error": {
    "code": "validation_error",
    "message": "This food could not be added to your log.",
    "fields": [
      { "field": "quantity", "code": "too_small", "message": "Quantity must be at least 0.1." }
    ]
  }
}
```

`fields` is present only for validation failures. `code` is stable and
machine-readable; `message` is written for a person.

**Status codes**

| Code | Meaning |
|---|---|
| 200 | Success |
| 201 | Created |
| 400 | Validation failure, malformed request, or a missing CSRF token |
| 401 | No session, or bad credentials |
| 403 | Authenticated but not permitted (editing a library food) |
| 404 | Not found — also returned for another user's record, so existence is not revealed |
| 409 | Conflict (duplicate name, a food still in use, a limit reached) |
| 429 | Too many failed sign-in attempts |
| 500 | Unexpected error |

**Authentication** — a session cookie, established by `POST /auth/login` or
`POST /auth/register`. The cookie is `HttpOnly`, `SameSite=Lax`, and `Secure` in
production.

**CSRF** — every `POST`, `PUT` and `DELETE` needs a token, sent either as a
`csrf_token` form field or in the `X-CSRFToken` header. The token is published in
every page as `<meta name="csrf-token">`. (Disabled in the `testing`
configuration; enabled and tested in `security_testing`.)

**Nutrition objects** always carry the same seven keys:

```json
{ "calories": 210.2, "carbs_g": 45.3, "protein_g": 6.3,
  "fat_g": 2.9, "sugar_g": 1.1, "fiber_g": 6.8, "sodium_mg": 195.0 }
```

Grams for everything except `calories` (kcal) and `sodium_mg` (mg), rounded to
one decimal place.

---

## Meta

### `GET /health`
Public. Liveness plus the size of the food library.

```json
{ "data": { "status": "ok", "version": "1.0.0",
            "library_foods": 265, "server_date": "2026-08-19" } }
```

### `GET /meta`
Public. Every enumeration and bound the client might need, so nothing has to be
hard-coded twice.

```json
{ "data": {
    "meal_types": ["breakfast", "lunch", "dinner", "snack"],
    "quantity_units": ["g", "serving"],
    "nutrients": ["calories", "carbs_g", "protein_g", "fat_g", "sugar_g", "fiber_g", "sodium_mg"],
    "food_categories": ["Grains & Cereals", "…"],
    "sex_values": ["male", "female", "other"],
    "activity_levels": ["sedentary", "light", "moderate", "active", "very_active"],
    "goal_types": ["lose", "maintain", "gain"],
    "bounds": {
      "quantity": { "min": 0.1, "max_grams": 5000.0, "max_servings": 50.0 },
      "goals": { "carbs_g": { "min": 20.0, "max": 1000.0 }, "…": {} },
      "food_per_100g": { "calories": { "min": 0.0, "max": 900.0 }, "…": {} }
    } } }
```

---

## Authentication

### `POST /auth/register`
Public. Creates an account and signs it in. New accounts receive default goals
immediately, so the dashboard works before the profile is filled in.

```json
{ "name": "Asha Kumar", "email": "asha@example.com", "password": "Passw0rd1" }
```

`201` → the user object. `400` invalid, `409` email already registered.

### `POST /auth/login`
Public. Throttled: after 5 failures for one account within 15 minutes, `429`.

```json
{ "email": "asha@example.com", "password": "Passw0rd1", "remember": false }
```

`200` → the user object. `401` for bad credentials — **identical** response for
an unknown email and a wrong password.

### `POST /auth/logout`
Ends the session. `200`.

### `GET /auth/me`
The signed-in user. Never includes the password hash.

```json
{ "data": { "id": 1, "name": "Asha Kumar", "email": "asha@example.com",
            "created_at": "2026-08-19T09:00:00", "has_profile": true, "has_goals": true } }
```

---

## Profile and goals

### `GET /profile` · `PUT /profile`

`PUT` body — all fields required except `dietary_preference`:

```json
{ "age": 30, "sex": "female", "height_cm": 165, "weight_kg": 62,
  "activity_level": "moderate", "goal_type": "maintain",
  "dietary_preference": "vegetarian" }
```

The response includes the derived BMI and its WHO category.

### `GET /goals` · `PUT /goals`

```json
{ "calories": 2000, "carbs_g": 200, "protein_g": 100, "fat_g": 70,
  "sugar_g": 50, "fiber_g": 28, "sodium_mg": 2000 }
```

All seven are required and bounds-checked. Cross-field rules apply: sugar and
fibre may not exceed carbohydrate, and the macronutrients must account for
50–135% of the calorie goal.

### `GET /goals/suggest`
Calculates goals from the profile without saving them.

```json
{ "data": { "goals": { "calories": 2130, "carbs_g": 240, "…": 0 },
            "bmr": 1340, "tdee": 2077,
            "explanation": "Mifflin-St Jeor gives a resting rate of 1340 kcal. …" } }
```

`400 profile_required` if the profile is incomplete.

### `POST /goals/apply-suggestion`
Calculates and saves them, marking the source as `recommended`.

---

## Foods

### `GET /foods`

| Parameter | Default | Notes |
|---|---|---|
| `q` | `""` | Name or category; truncated to 60 characters |
| `category` | `""` | Must be a known category; anything else is ignored |
| `scope` | `all` | `all`, `library`, `custom` |
| `page` | `1` | 1–500 |
| `per_page` | `20` | 1–50 |

Results are ranked exact name → name starts with → name contains → category
match, alphabetically within each rank, so the order is stable.

```json
{ "data": {
    "items": [ { "id": 42, "name": "Chapati / roti (whole wheat)",
                 "category": "Indian Dishes", "source": "Recipe (IFCT 2017 / USDA SR28)",
                 "source_ref": "yield 40 g from IFCT A019 x30g, …",
                 "serving_description": "1 chapati", "serving_size_g": 40.0,
                 "is_custom": false,
                 "per_100g": { "…": 0 }, "per_serving": { "…": 0 } } ],
    "pagination": { "total": 3, "page": 1, "per_page": 20,
                    "total_pages": 1, "has_prev": false, "has_next": false },
    "query": "roti", "category": "", "scope": "all" } }
```

Visibility: the shared library plus the caller's own custom foods. Another user's
custom food never appears.

### `GET /foods/categories`
Only categories that actually contain a visible food.

### `GET /foods/{id}`
One food, plus its Meal Balance Score for a single serving. `404` if it does not
exist **or** belongs to someone else.

### `GET /foods/{id}/preview?quantity=2&unit=serving`
Nutrition for a hypothetical quantity, without logging anything. Powers the live
preview in the add-food dialog.

```json
{ "data": { "food": { "…": 0 }, "quantity": 2.0, "unit": "serving",
            "grams": 80.0, "nutrition": { "…": 0 }, "balance": { "…": 0 } } }
```

### `POST /foods` · `PUT /foods/{id}` · `DELETE /foods/{id}`

```json
{ "name": "Homemade granola", "category": "Grains & Cereals",
  "serving_description": "1/2 cup", "serving_size_g": 55,
  "calories": 450, "carbs_g": 60, "protein_g": 11,
  "fat_g": 18, "sugar_g": 18, "fiber_g": 8, "sodium_mg": 60 }
```

Values are **per 100 g**. `201` on create. The response may include a `warning`
when the stated energy disagrees with the macronutrients by more than 30% — the
food is still saved.

`403 library_food_immutable` when the target is a library food.
`409 duplicate_food_name` for a name the user already has.
`409 food_in_use` when deleting a food that log entries still reference.
`409 custom_food_limit` at 200 custom foods.

---

## Meal entries

### `GET /entries?date=YYYY-MM-DD`
Defaults to today. Returns a flat list and the same entries grouped by meal.

### `POST /entries`

```json
{ "food_id": 42, "meal_type": "lunch", "quantity": 2,
  "unit": "serving", "log_date": "2026-08-19", "note": "with ghee" }
```

`log_date` is optional and defaults to today. `unit` is optional and defaults to
`serving`. `note` is optional, 200 characters maximum.

`201` →

```json
{ "data": { "entry": {
    "id": 7, "food_id": 42, "food_name": "Chapati / roti (whole wheat)",
    "food_category": "Indian Dishes", "serving_description": "1 chapati",
    "serving_size_g": 40.0, "log_date": "2026-08-19", "meal_type": "lunch",
    "quantity": 2.0, "unit": "serving",
    "quantity_label": "2 servings (1 chapati)", "grams": 80.0,
    "note": "with ghee", "nutrition": { "…": 0 },
    "created_at": "2026-08-19T12:30:00" } } }
```

`400` for a bad quantity, unit, meal type or date (including any future date).
`404` if the food is not visible. `409 daily_entry_limit` at 60 entries for a day.

### `GET /entries/{id}` · `PUT /entries/{id}` · `DELETE /entries/{id}`

`PUT` body:

```json
{ "meal_type": "dinner", "quantity": 1.5, "unit": "g", "log_date": "2026-08-18" }
```

The food cannot be changed — delete and re-add instead. **`log_date` omitted
means "leave the date alone"**, unlike on create where it means "today"; that
distinction exists so editing a quantity cannot silently move a backdated entry.

All three return `404` for an entry belonging to another user.

---

## Dashboard

### `GET /dashboard?date=YYYY-MM-DD`
Everything the daily view needs, in one response.

```json
{ "data": {
  "date": "2026-08-19",
  "date_label": "Wednesday, 19 August 2026",
  "is_today": true,
  "entry_count": 7,
  "has_entries": true,
  "totals": { "calories": 1097.1, "carbs_g": 170.9, "…": 0 },
  "net_carbs_g": 139.4,
  "macro_split": { "carbs_percent": 57.0, "protein_percent": 13.0,
                   "fat_percent": 30.0, "total_kcal": 1195.5 },
  "goals": { "calories": 2200, "carbs_g": 240, "…": 0, "source": "custom" },
  "carb_budget": {
    "target_g": 240.0, "consumed_g": 170.9,
    "remaining_g": 69.1, "over_by_g": 0.0,
    "percent_used": 71.2, "percent_used_capped": 71.2,
    "status": "on_track", "status_label": "On track",
    "message": "You are using your carbohydrate budget at a steady pace.",
    "is_over_budget": false },
  "goal_progress": [
    { "key": "carbs_g", "label": "Carbohydrates", "unit": "g",
      "consumed": 170.9, "goal": 240.0, "remaining": 69.1, "over_by": 0.0,
      "percent": 71.2, "percent_capped": 71.2, "status": "met", "is_limit": true } ],
  "meals": [
    { "meal_type": "breakfast", "label": "Breakfast", "entry_count": 2,
      "is_empty": false, "entries": [], "totals": {},
      "balance": { "score": 86, "grade": "Excellent", "components": [] } } ],
  "day_balance": { "score": 92, "scorable": true, "grade": "Excellent",
                   "grade_key": "excellent", "components": [],
                   "weakest_component": "protein",
                   "suggestion": "Weakest area is protein adequacy. …" } } }
```

`carb_budget`, `goals` and `goal_progress` are `null` / `[]` when the user has no
goals. `day_balance.score` is `null` below the 20 kcal scoring floor, with
`scorable: false` and a `reason`.

A balance component looks like:

```json
{ "key": "protein", "label": "Protein adequacy",
  "points": 14.2, "max_points": 20.0, "percent": 71.0,
  "value": 3.55, "unit": "g per 100 kcal",
  "target": "at least 5 g per 100 kcal",
  "advice": "Add a protein source such as dal, paneer, eggs, chicken or yoghurt." }
```

---

## History

### `GET /history?end=YYYY-MM-DD&days=7`
`days` is 1–90, default 7. `end` defaults to today.

```json
{ "data": {
  "start_date": "2026-08-13", "end_date": "2026-08-19", "days": 7,
  "series": [
    { "date": "2026-08-13", "weekday": "Thu", "day_of_month": 13, "label": "13 Aug",
      "totals": { "…": 0 }, "logged": true,
      "carb_percent": 72.0, "carb_status": "on_track",
      "within_carb_budget": true, "balance_score": 90 } ],
  "summary": {
    "days_in_window": 7, "days_logged": 7, "days_within_carb_budget": 5,
    "averages": { "…": 0 }, "best_carb_day": "2026-08-14", "has_data": true,
    "goal_comparison": { "carbs_g": { "average": 189.8, "goal": 240.0, "percent": 79.1 } } },
  "goals": { "…": 0 } } }
```

Days with no entries are present with zero totals and `logged: false`, so a chart
can never silently shift its bars. Averages are taken over logged days only.

---

## Scoring

### `GET /score?calories=500&carbs_g=62.5&protein_g=25&fat_g=16.67&sugar_g=8&fiber_g=7.5&sodium_mg=400`

Scores an arbitrary set of totals without touching the log. Exposed so the Meal
Balance Score can be exercised directly, which is what the boundary and
equivalence tests use.

Missing parameters default to `0`; a negative or non-numeric value gives `400`.

---

## A worked session

```bash
BASE=http://127.0.0.1:5000/api/v1
JAR=$(mktemp)

curl -s -c $JAR -b $JAR -X POST $BASE/auth/login \
     -H 'Content-Type: application/json' \
     -d '{"email":"demo@glucotrack.test","password":"Demo1234"}'

curl -s -b $JAR "$BASE/foods?q=chapati"
curl -s -b $JAR "$BASE/foods/42/preview?quantity=2&unit=serving"

curl -s -c $JAR -b $JAR -X POST $BASE/entries \
     -H 'Content-Type: application/json' \
     -d '{"food_id":42,"meal_type":"lunch","quantity":2,"unit":"serving"}'

curl -s -b $JAR "$BASE/dashboard"
curl -s -b $JAR "$BASE/history?days=7"
```

(With the default `development` configuration, CSRF is enforced; add
`-H "X-CSRFToken: <token from the page's meta tag>"` to the write requests, or
run with `GLUCOTRACK_CONFIG=testing` for scripted exploration.)
