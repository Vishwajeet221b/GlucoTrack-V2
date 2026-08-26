# GlucoTrack

**Carbohydrate-aware meal tracking and nutrition verification system**

GlucoTrack is a food-logging web application built as a Software Verification and
Testing coursework project. You log what you eat; it works out the nutrition from
a local food database, compares it with your daily goals, and answers one
question prominently: **how much of today's carbohydrate budget have you used?**

Everything it calculates is a documented rule. There is no machine learning, no
image recognition and no external nutrition API — the 265-food database ships
with the project and is built from two published composition tables.

---

## Contents

| Document | What it covers |
|---|---|
| [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md) | Functional and non-functional requirements, with test traceability |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Layering, data model, request flow, design decisions |
| [`docs/TESTING.md`](docs/TESTING.md) | Test strategy, the nine test categories, boundary tables, defects found |
| [`docs/DATASET.md`](docs/DATASET.md) | Where the food data comes from and how it is normalised |
| [`docs/API.md`](docs/API.md) | JSON API reference |

---

## Quick start

Requires **Python 3.10 or newer**. No Node.js, no build step, no external services.

```bash
# 1. Install dependencies (a virtual environment is recommended)
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

# 2. Create the database, load the food library and a demo account
python manage.py bootstrap --demo

# 3. Run it
python run.py
```

Open <http://127.0.0.1:5000> and sign in as:

```
email:    demo@glucotrack.test
password: Demo1234
```

The demo account has a profile, goals and seven days of logged meals, so every
screen has something to show immediately.

To start empty instead, drop `--demo` and register your own account.

---

## Running the tests

```bash
pytest                              # everything, including the browser tests
pytest --ignore=tests/e2e           # everything except the browser tests (fast)
pytest -m unit                      # just the pure-calculation tests (<1 s)
pytest -m "boundary or equivalence" # just the systematic test-design suites
pytest -m security                  # just the security tests
pytest -m regression                # the release gate
pytest --cov --cov-report=html      # with a coverage report in reports/coverage
```

Current state:

| Suite (by directory) | Tests | Runtime |
|---|---:|---:|
| `tests/unit` | 605 | ~1 s |
| `tests/integration` | 322 | ~30 s |
| `tests/functional` | 99 | ~9 s |
| `tests/security` | 176 | ~15 s |
| `tests/performance` | 27 | ~2 s |
| **subtotal (no browser)** | **1229** | **~100 s** |
| `tests/e2e` (Selenium) | 80 | ~145 s |
| **total** | **1309** | **~4 min** |

Markers cut across directories, so these overlap with the table above:
319 negative, 179 boundary-value, 56 equivalence-class, 206 security,
221 regression.

Statement/branch coverage of the `app/` package is **94.7%**.

### Browser tests

The Selenium suite drives a real Chrome against a live server. It needs Chrome
or Chromium plus a **matching** chromedriver. The easiest way to get one:

```bash
# Check your browser's major version, then install the matching wheel
pip install "chromedriver-py==141.0.7390.65"     # for Chrome/Chromium 141.x
```

Or point the suite at binaries you already have:

```bash
export GLUCOTRACK_CHROME_BINARY=/path/to/chrome
export GLUCOTRACK_CHROMEDRIVER=/path/to/chromedriver
export GLUCOTRACK_E2E_HEADLESS=0     # watch it run in a visible window
pytest -m e2e
```

If no usable pair is found the browser tests **skip** with an explanatory
message; the rest of the suite still runs. Failing browser tests write a
screenshot to `tests/e2e/screenshots/`.

---

## What it does

**Accounts and goals** — register, sign in, sign out, change password. Keep a
nutrition profile (age, sex, height, weight, activity level, weight goal) and set
daily targets for calories, carbohydrate, protein, fat, sugar, fibre and sodium.
Goals can be typed in, or calculated from the profile with the Mifflin-St Jeor
equation.

**Food database** — 265 foods searchable by name or category, each showing
nutrition per serving and per 100 g together with the published record it came
from. Add your own foods with per-100 g values; validation rejects impossible
combinations before they reach the log.

**Meal logging** — log foods to breakfast, lunch, dinner or a snack, in grams or
in servings, for today or any past date. Edit or delete any entry. All nutrition
is *derived* from the food and the quantity, so correcting a food corrects every
entry that uses it.

**Daily carbohydrate budget** — the headline feature. A gauge shows the target,
the amount consumed, the percentage used and how much is left, with a status
band (comfortable / on track / near limit / over budget). Going over reports the
overshoot explicitly rather than a negative number.

**Meal Balance Score** — a transparent 0-100 score for each meal and for the
whole day, built from five published rules on protein, fibre, carbohydrate share
of energy, sugar and sodium. Each component shows its measurement, its target and
the points it earned. Deterministic and portion-independent.

**Seven-day progress** — carbohydrate and macronutrient charts drawn as inline
SVG, a matching data table, daily averages against goals, and a count of days
inside the carbohydrate budget. Days with no entries appear as gaps rather than
being silently dropped.

**Throughout** — field-level validation messages, meaningful empty states, strict
per-user authorisation, CSRF protection, hardened response headers, login
throttling, and a light/dark theme.

---

## Project layout

```
glucotrack/
├── app/                     the application
│   ├── core/                pure calculation logic - no Flask, no database
│   │   ├── nutrition.py       serving scaling, aggregation, carbohydrate budget
│   │   ├── scoring.py         the Meal Balance Score
│   │   ├── goals.py           BMR / TDEE / recommended goals
│   │   ├── history.py         seven-day window aggregation
│   │   └── validation.py      the bounds table and every validator
│   ├── services/            orchestration: database + core
│   ├── blueprints/          HTTP: pages, auth, JSON API
│   ├── templates/           Jinja templates
│   ├── static/              CSS and dependency-free JavaScript
│   ├── models.py            SQLAlchemy models and schema constraints
│   ├── security.py          headers and the login throttle
│   └── config.py            one configuration class per run mode
├── data/                    the food database and the tool that builds it
│   ├── foods.csv              the shipped library (generated, committed)
│   ├── sources/               USDA SR28 and IFCT 2017 source files
│   └── build_dataset.py       regenerates foods.csv from the sources
├── tests/                   1309 tests across nine categories
├── docs/                    requirements, architecture, testing, dataset, API
├── scripts/                 smoke check, dev server, screenshots
├── manage.py                bootstrap / seed / demo / reset / stats / routes
└── run.py                   development entry point
```

---

## Management commands

```bash
python manage.py bootstrap          # create the schema and load the food library
python manage.py bootstrap --demo   # ... and create the demo account
python manage.py seed               # reload the food library only
python manage.py demo               # create or refresh the demo account
python manage.py reset --demo       # drop everything and start again
python manage.py stats              # row counts
python manage.py routes             # every URL rule

python data/build_dataset.py        # regenerate data/foods.csv from the sources
python scripts/smoke.py             # 54-check end-to-end smoke test
```

---

## Configuration

Settings come from environment variables (see `.env.example`); every one has a
working default, so nothing needs to be configured to run locally.

| Variable | Default | Purpose |
|---|---|---|
| `GLUCOTRACK_CONFIG` | `development` | `development`, `testing`, `security_testing`, `production` |
| `GLUCOTRACK_SECRET_KEY` | a development value | Session signing key — **must** be set in production |
| `GLUCOTRACK_DATABASE_URI` | `sqlite:///instance/glucotrack.sqlite3` | Any SQLAlchemy URL |
| `GLUCOTRACK_FOODS_CSV` | `data/foods.csv` | Food library to seed from |
| `GLUCOTRACK_COOKIE_SECURE` | `0` (`1` in production) | Send cookies only over HTTPS |

---

## Not medical advice

GlucoTrack is a food-logging and nutrition-arithmetic tool built for a university
coursework project. It does not diagnose, treat or manage any medical condition,
and it is not a substitute for advice from a doctor or a registered dietitian.

## Data sources and licensing

The food database is compiled from two published sources, both redistributed
here with attribution:

* **USDA National Nutrient Database for Standard Reference, Release 28** — U.S.
  Department of Agriculture, Agricultural Research Service (public domain).
* **Indian Food Composition Tables 2017** — National Institute of Nutrition,
  ICMR, Hyderabad, via the MIT-licensed `@ifct2017/compositions` release.

See [`docs/DATASET.md`](docs/DATASET.md) for exactly how the shipped table was
derived, including the two documented source corrections.
