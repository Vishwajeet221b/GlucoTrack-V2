# Architecture

## 1. Overview

GlucoTrack is a server-rendered Flask application with a JSON API alongside it,
backed by SQLite through SQLAlchemy. It is deliberately small and boring: one
process, one database file, no build step, no external services.

The organising idea is a **one-way dependency chain**:

```
  ┌─────────────────────────────────────────────────────────────┐
  │  blueprints/      HTTP: routing, request parsing, responses  │
  │  pages · auth · api                                          │
  └───────────────────────────┬─────────────────────────────────┘
                              │ calls
  ┌───────────────────────────▼─────────────────────────────────┐
  │  services/        orchestration: "what should happen"        │
  │  food · entry · dashboard · user · seed                      │
  └──────────┬────────────────────────────────┬─────────────────┘
             │ queries                        │ calls
  ┌──────────▼──────────────┐      ┌──────────▼─────────────────┐
  │  models.py              │      │  core/                     │
  │  SQLAlchemy + schema    │      │  pure calculation          │
  │  constraints            │      │  no Flask, no SQLAlchemy   │
  └─────────────────────────┘      └────────────────────────────┘
```

`app/core` imports nothing above it. That is the single most important
architectural decision in the project, and it exists for a testing reason: the
nutrition mathematics — the part a marker most wants to see verified — can be
exercised exhaustively with no application, no request context and no database.
605 of the 1309 tests run in about one second because of it.

The dependency direction is not just a convention; it is asserted by
`test_nfr06_the_calculation_core_has_no_framework_dependencies`, which reads the
source of every `app/core` module and fails if it imports Flask or SQLAlchemy.

---

## 2. Technology choices

| Choice | Reason |
|---|---|
| **Flask** | Small enough to read end to end. Nothing is hidden behind convention, so the request path is explainable in a viva. |
| **SQLAlchemy 2.0 + SQLite** | Zero configuration for a marker: clone, install, run. Parameterised queries give SQL-injection resistance structurally. `CHECK` constraints put a second line of defence under the application-level validation. |
| **Server-rendered Jinja + vanilla JS** | No build step, no `node_modules`, no bundler version to go stale. It also makes the browser tests deterministic: pages arrive fully formed, so assertions do not race a client-side render. |
| **Flask-Login** | Session management and the `@login_required` decorator, without writing authentication primitives by hand. |
| **Flask-WTF** | CSRF tokens for both HTML forms and API calls. |
| **pytest** | Markers give the nine required test categories as first-class selectors; fixtures give clean per-test isolation. |
| **Selenium WebDriver** | Required by the brief; drives a real Chrome against a live server. |

Deliberately **not** used: a JavaScript framework, a CSS framework, a charting
library, a task queue, a cache, Docker. Each would have added setup cost without
adding anything the requirements ask for.

---

## 3. Layers in detail

### 3.1 `app/core` — the calculation core

Five modules, all pure functions, all deterministic, none aware that a web
application exists.

| Module | Responsibility |
|---|---|
| `constants.py` | Nutrient keys, meal types, categories, enumerations, energy factors |
| `nutrition.py` | Quantity → grams, per-100 g scaling, aggregation, the carbohydrate budget, per-nutrient goal progress, macronutrient energy split |
| `scoring.py` | The Meal Balance Score: ramp helpers, five components, grade bands |
| `goals.py` | Mifflin-St Jeor, activity factors, calorie targets, macronutrient split, BMI |
| `history.py` | The seven-day window, gap filling, window summaries |
| `validation.py` | The bounds table, primitive cleaners, one validator per payload |

Two properties are enforced by tests rather than convention:

* **Purity** — inputs are never mutated, and repeated calls give identical
  results (`TestPurity`, `test_result_is_deterministic`).
* **Rounding discipline** — `scale_per_100g` takes an `ndigits` argument.
  Aggregations pass `ndigits=None`, sum at full precision, and round once at the
  end, so a day of 20 entries does not drift from repeated rounding.

### 3.2 `app/models.py` — persistence

Six tables: `users`, `profiles`, `goals`, `foods`, `meal_entries`,
`login_attempts`.

The schema carries `CHECK` constraints that duplicate the application's bounds:
age between 13 and 120, calories per 100 g at most 900, quantity strictly
positive, `meal_type` and `unit` restricted to their enumerations. This is
deliberate defence in depth — the application validates for a good error message,
the database validates because it is the last thing standing. A test seeds a
deliberately impossible food and asserts the database refuses it.

Derived values live on the models as properties (`Food.per_serving`,
`MealEntry.nutrition`) and delegate straight to `app.core`, so there is exactly
one implementation of every calculation.

**Ownership** is modelled by a nullable `foods.owner_id`:

* `owner_id IS NULL` → shared library food: readable by all, writable by none.
* `owner_id = <user>` → custom food: visible only to that user.

That single column removes a whole class of authorisation bug, because the
visibility predicate is written once in `food_service.visibility_filter`.

### 3.3 `app/services` — orchestration

The only layer that talks to both the database and the core. Blueprints never
query; the core never persists.

| Service | Responsibility |
|---|---|
| `food_service` | Search with ranking and LIKE escaping, visibility, custom-food lifecycle |
| `entry_service` | Meal entry CRUD, always scoped to one user, with eager loading |
| `dashboard_service` | Assembles the daily payload and the history payload from core functions |
| `user_service` | Registration, authentication, profile and goal persistence |
| `seed_service` | Idempotent loading of the food library from CSV |

`dashboard_service` is worth singling out: it *arranges* data and calculates
nothing. Every number it returns came from `app.core`. That is what lets the
integration tests assert `dashboard.carb_budget == carb_budget(goal, total)` —
comparing the assembled response against the pure function directly.

### 3.4 `app/blueprints` — HTTP

| Blueprint | Prefix | Responsibility |
|---|---|---|
| `pages` | `/` | Server-rendered pages plus HTML form endpoints (POST-redirect-GET) |
| `auth` | `/` | Register, sign in, sign out, change password |
| `api` | `/api/v1` | The JSON API |

Both surfaces call the same services and the same validators, so a rule cannot
be enforced on one and forgotten on the other. Several tests deliberately assert
the two agree.

Error handling is centralised in `app/errors.py`. One handler decides the shape
by path: `/api/*` gets `{"error": {"code", "message", "fields"}}`, everything else
gets a rendered error page. Because the code is stable and machine-readable, the
negative tests assert on `code` rather than scraping prose out of HTML.

### 3.5 Frontend

Three CSS-free-of-frameworks ideas carry the interface:

* **Design tokens** — one set of CSS custom properties defines surfaces, ink,
  three categorical series colours (carbohydrate / protein / fat) and four
  reserved status colours. Dark mode is a second, deliberately chosen set of
  steps for the dark surface, not an automatic inversion.
* **Progressive enhancement** — every action works without JavaScript. The
  add-food dialog wraps a real `<form>` posting to `/entries`; JavaScript only
  adds live search and a nutrition preview. Turning JavaScript off costs polish,
  never function.
* **Hand-rolled SVG charts** — `static/js/charts.js` draws the progress charts
  with no library and no CDN. Every value in a chart is also present in the table
  beneath it, so nothing is gated behind a chart or a tooltip.

`data-testid` attributes exist purely for the browser tests, so a CSS class or a
copy change cannot break the Selenium suite by accident.

---

## 4. Data model

```
   users ──1:1── profiles
     │
     ├───1:1── goals
     │
     ├───1:N── meal_entries ──N:1── foods
     │                                 │
     └───1:N── foods (custom, owner_id set)

   login_attempts  (identifier, attempted_at)  - no foreign key by design
```

| Table | Key columns |
|---|---|
| `users` | `email` (unique, indexed), `password_hash`, `is_disabled` |
| `profiles` | `user_id` (unique), age, sex, height, weight, activity, goal type |
| `goals` | `user_id` (unique), the seven daily targets, `source` |
| `foods` | `external_id` (unique), `name`, `category`, seven nutrients **per 100 g**, `serving_size_g`, `owner_id` (nullable), `source`, `source_ref` |
| `meal_entries` | `user_id`, `food_id`, `log_date`, `meal_type`, `quantity`, `unit`, `note` |
| `login_attempts` | `identifier`, `attempted_at` |

Indexes exist on `foods(name)`, `foods(category, name)`,
`meal_entries(user_id, log_date)` and `meal_entries(user_id, log_date, meal_type)`
— the three access patterns the application actually uses.

`login_attempts` has no foreign key on purpose: an attempt against an address
that was never registered must still be recorded, or the throttle could be
side-stepped by guessing addresses.

### Why nutrition is derived, not copied

A meal entry stores `food_id`, `quantity` and `unit` — never a snapshot of the
nutrition. Correcting a food therefore corrects every entry that uses it, which
is what a user expects when they fix a typo in their own recipe. The cost is that
a food cannot be deleted while entries reference it; the application detects that
and asks the user to remove the entries first, rather than silently rewriting
their history.

---

## 5. Request flow

Logging a chapati, end to end:

```
POST /api/v1/entries  {"food_id": 42, "meal_type": "lunch",
                       "quantity": 2, "unit": "serving"}
   │
   ├─ Flask-WTF verifies the CSRF token
   ├─ Flask-Login resolves the session to a user, or returns 401
   │
   ├─ api.create_entry
   │     └─ validation.validate_entry(payload)
   │            bounds, enumerations, date rules  → ValidationError → 400
   │
   ├─ entry_service.create_entry(user_id, data)
   │     ├─ food_service.get_visible_food(42, user_id) → 404 if not visible
   │     ├─ daily entry limit check                    → 409 if exceeded
   │     └─ nutrition.quantity_to_grams(2, "serving", 40) → 80 g
   │            (revalidates the quantity/unit/serving combination)
   │
   ├─ commit
   └─ 201 {"data": {"entry": {... "grams": 80.0, "nutrition": {...}}}}
```

Then the dashboard:

```
GET /api/v1/dashboard?date=2026-08-19
   │
   ├─ dashboard_service.build_day(user, date)
   │     ├─ entry_service.entries_for_day()      one query, foods eager-loaded
   │     ├─ per entry: nutrition.scale_per_100g(food.per_100g, grams)
   │     ├─ per meal:  nutrition.sum_nutrition() + scoring.meal_balance_score()
   │     ├─ day:       nutrition.sum_nutrition() over unrounded values
   │     ├─           nutrition.carb_budget(goal.carbs_g, totals["carbs_g"])
   │     └─           nutrition.nutrient_progress() per nutrient
   └─ 200 {"data": {...}}
```

Every calculation in that second flow is a pure function that is separately unit
tested.

---

## 6. Security design

| Control | Implementation | Where it is tested |
|---|---|---|
| Password storage | Werkzeug `scrypt` (a cheap PBKDF2 in tests, so the suite stays fast) | `TestPasswordHandling` |
| Session management | Flask-Login, signed cookie, `HttpOnly`, `SameSite=Lax`, `Secure` in production, `session_protection="strong"` | `TestCookieFlags`, `TestSessionHandling` |
| CSRF | Flask-WTF on every state-changing request; token in a form field or the `X-CSRFToken` header | `tests/security/test_csrf_and_headers.py` |
| Authorisation | Every identifier-taking service call is scoped to `current_user.id` | `tests/security/test_authorization.py` |
| Resource enumeration | Another user's record returns **404**, not 403, so existence is not confirmed | `test_the_response_does_not_leak_that_the_id_exists` |
| SQL injection | SQLAlchemy bound parameters everywhere, plus explicit LIKE metacharacter escaping in search | `TestSqlInjectionInSearch` |
| Cross-site scripting | Jinja autoescaping, plus `script-src 'self'` with no inline scripts or handlers | `TestCrossSiteScripting`, `TestContentSecurityPolicy` |
| User enumeration | One message and one status code for both "unknown email" and "wrong password" | `test_unknown_and_wrong_password_give_the_same_answer` |
| Brute force | Sliding-window throttle: 5 failures per account per 15 minutes → 429 | `TestLoginThrottling`, `tests/unit/test_throttle.py` |
| Open redirect | `?next=` accepts same-site paths only | `test_the_next_parameter_cannot_redirect_off_site` |
| Response headers | `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, CSP, HSTS when secure | `TestSecurityHeaders` |

Two design notes worth defending in a viva:

**Why 404 instead of 403 for another user's record.** A 403 confirms the
identifier exists. Returning an identical 404 for "does not exist" and "is not
yours" means an attacker enumerating identifiers learns nothing. A test asserts
the two responses are byte-identical.

**Why the login throttle is split in two.** `LoginThrottlePolicy` is a pure
decision function over a list of timestamps and a "now" value; only
`DatabaseLoginThrottle` touches the database and the clock. That lets the tests
check the exact moment a lockout expires without sleeping, which is the
difference between a reliable test and a flaky one.

---

## 7. Configuration

One class per run mode in `app/config.py`, selected by name:

| Mode | Database | CSRF | Throttle | Password hash |
|---|---|---|---|---|
| `development` | file SQLite | on | on | scrypt |
| `testing` | in-memory SQLite | **off** | **off** | cheap PBKDF2 |
| `security_testing` | in-memory SQLite | **on** | **on** (3 attempts) | cheap PBKDF2 |
| `production` | from the environment | on | on | scrypt |

`testing` disables CSRF and throttling so that 1229 tests can post JSON directly
without ceremony. `security_testing` exists precisely so those protections are
still under test — the CSRF and throttle suites run against it. Turning a
control off for convenience without testing it elsewhere would be the classic
way to ship a broken protection.

---

## 8. The dataset build

`data/` is a separate, build-time deliverable. It reads two published source
tables, applies documented normalisations and corrections, and writes
`data/foods.csv`, which is committed so the application never needs the build
tools at runtime.

```
data/sources/usda_sr28_ABBREV.txt   ─┐
data/sources/usda_sr28_FOOD_DES.txt ─┤→ sr28.py  ─┐
data/sources/ifct2017_compositions.csv → ifct.py ─┤→ build_dataset.py → foods.csv
                                                  │
curation_usda.py / curation_ifct.py / curation_recipes.py
```

The build performs its own sanity checks (duplicate detection, range checks,
cross-field rules, an Atwater energy cross-check) and refuses to pass `--strict`
if any fail. `tests/unit/test_dataset_integrity.py` re-asserts all of them
against the committed file, so a bad rebuild is caught by the test suite and not
only by whoever ran the build.

See [`DATASET.md`](DATASET.md) for the sources, the normalisations and the two
corrections that were needed.

---

## 9. Known limitations

Stated plainly, because a project that claims no limitations is not being
honest about its scope.

* **SQLite and a single process.** Fine for one user on a laptop, which is the
  stated scope. Concurrent writes from multiple workers would need PostgreSQL;
  the SQLAlchemy layer would not change, only the URL.
* **Sessions are server-signed cookies**, so signing out on one device does not
  invalidate a session on another. A session table would be needed for that.
* **The food database is a curated subset**, not the whole of USDA SR28. 265
  foods cover everyday eating and Indian staples; a user with an unusual diet
  will need custom foods.
* **Recipe-derived dishes are estimates.** A dish computed from a standard
  recipe is only as good as that recipe; a home cook's dal will differ. Every
  such row says so in its `source_ref`.
* **No unit system beyond grams and servings.** Ounces, cups and millilitres
  would each need a density or a conversion table.
* **The seven-day history is not cached.** At 30 days and 360 entries it is
  still comfortably inside budget, but a year of data would want a daily-totals
  rollup table.
