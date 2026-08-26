# Testing

This is the document the coursework is really about. It states the strategy, maps
each required test category to the code that implements it, records the
systematic test-design work (boundary values, equivalence classes), lists the
defects the suite actually found, and is honest about what is not covered.

---

## 1. Strategy

### 1.1 The testing pyramid, made real by the architecture

```
                    ┌──────────────┐
                    │  e2e     80  │   Selenium, real browser, real server
                  ┌─┴──────────────┴─┐
                  │ functional   99  │   whole features through HTTP
                ┌─┴──────────────────┴─┐
                │ integration     322  │   API + service + database together
              ┌─┴──────────────────────┴─┐
              │ unit               605   │   pure functions, no I/O at all
              └──────────────────────────┘

              cross-cutting: 176 security · 27 performance
```

The shape is not an accident. `app/core` has no framework dependencies, so the
nutrition mathematics can be tested exhaustively at the cheapest level: 605 unit
tests run in about **one second**. That speed is what makes it affordable to test
every boundary of every bound rather than a representative sample.

### 1.2 Principles applied throughout

**Test behaviour against a specification, not code against itself.** The bounds
table, the carbohydrate status bands and the five score components are stated in
`docs/REQUIREMENTS.md`; the tests assert against those numbers. Several tests
compute the expected value independently rather than calling the function under
test twice.

**Every test names the thing it protects.** Test names are sentences:
`test_over_budget_reports_overshoot_not_negative_remaining`,
`test_the_response_does_not_leak_that_the_id_exists`. A failure line should tell
you what broke without opening the file.

**No sleeps, anywhere.** The browser suite uses explicit waits only, and the
login-throttle tests inject the clock instead of waiting for real time to pass.
There is not one `time.sleep` in `tests/`.

**Isolation over cleverness.** Each test gets a fresh in-memory database seeded
with a 36-food fixture. Tests can run in any order and none depends on another.

**Negative cases are first-class.** 319 of the 1309 tests are negative: invalid,
hostile or nonsensical input that must be refused. Refusing correctly is a
feature, so it is tested like one.

---

## 2. The nine categories

| Category | Marker | Count | Location | What it verifies |
|---|---|---:|---|---|
| Unit | `unit` | 605 | `tests/unit/` | Pure calculation: scaling, budget, score, goals, history, validation, throttle, dataset readers |
| Integration | `integration` | 322 | `tests/integration/` | API + service + ORM + schema working together |
| Functional / system | `functional` | 99 | `tests/functional/` | Complete user journeys through HTTP; requirement traceability |
| Negative | `negative` | 319 | throughout | Invalid, malformed and hostile input |
| Boundary value | `boundary` | 179 | throughout | On, just inside and just outside every documented bound |
| Equivalence class | `equivalence` | 56 | throughout | One representative per input partition |
| Security | `security` | 206 | `tests/security/` | Authorisation, injection, XSS, CSRF, headers, credentials, throttling |
| Performance | `performance` | 27 | `tests/performance/` | Response-time budgets and, more usefully, query-count budgets |
| End-to-end / regression | `e2e`, `regression` | 80 / 221 | `tests/e2e/` | Real browser against a live server; the release gate |

Directory totals (1229 without the browser suite, 1309 with it) differ from
marker totals because markers cross directories: a Selenium test that checks
authorisation carries both `e2e` and `security`.

### Running a slice

```bash
pytest -m unit                          # ~1 s
pytest -m "boundary or equivalence"     # systematic test-design suites
pytest -m negative
pytest -m security
pytest -m performance
pytest -m regression                    # release gate
pytest -m e2e                           # browser only
pytest --ignore=tests/e2e               # everything except the browser
pytest --cov --cov-report=html          # coverage → reports/coverage/index.html
```

---

## 3. Unit testing

### 3.1 What is covered

| Module | Test file | Focus |
|---|---|---|
| `core/nutrition.py` | `test_nutrition_scaling.py` | Quantity conversion, per-100 g scaling, aggregation, macro split, purity |
| `core/nutrition.py` | `test_carb_budget.py` | The carbohydrate budget and the three status thresholds |
| `core/scoring.py` | `test_scoring.py` | Ramp helpers, five components, composition, grades, invariants |
| `core/goals.py` | `test_goals.py` | Mifflin-St Jeor, activity factors, calorie targets, macro split, BMI |
| `core/history.py` | `test_history.py` | Window construction, gap filling, summaries |
| `core/validation.py` | `test_validation.py` | Every bound, every enumeration, every cross-field rule, the error contract |
| `security.py` | `test_throttle.py` | The sliding-window throttle policy |
| `data/foods.csv` | `test_dataset_integrity.py` | The shipped data treated as a deliverable |
| `data/sr28.py`, `data/ifct.py` | `test_dataset_readers.py` | Source parsing and unit conversion |

### 3.2 Properties, not just examples

Several tests assert a property that must hold across the input space rather
than one worked example:

* **Linearity** — scaling by *k* multiplies every nutrient by *k*, checked for
  k ∈ {2, 3, 7, 25}.
* **Portion independence** — doubling or ten-folding a meal must not change its
  Balance Score.
* **Monotonicity** — adding protein never lowers the score; adding sugar never
  raises it, checked across a sweep of values.
* **Determinism** — the same input gives an identical result on 25 consecutive
  calls.
* **Purity** — input mappings are never mutated.
* **Order independence** — `sum_nutrition([a, b]) == sum_nutrition([b, a])`.
* **Internal consistency** — the visible component points sum to the visible
  score; the status badge always agrees with the percentage printed beside it.

---

## 4. Boundary-value analysis

Every numeric bound is tested at four points: **below**, **on**, **just inside**
and **above**. Bounds are inclusive throughout, so the value *on* the bound is
accepted.

### 4.1 Quantities (`test_nutrition_scaling.py`)

| Input | Below | On (accepted) | On (accepted) | Above |
|---|---|---|---|---|
| Quantity in grams | 0.09 ✗ | 0.1 ✓ | 5000 ✓ | 5000.01 ✗ |
| Quantity in servings | 0.09 ✗ | 0.1 ✓ | 50 ✓ | 50.01 ✗ |
| Serving size | 0 ✗ | 0.1 ✓ | 2000 ✓ | 2000.1 ✗ |

Plus a composite case: 40 servings is inside the servings cap, but at 200 g per
serving it resolves to 8000 g and is refused. That interaction is exactly what
single-variable boundary testing misses, so it has its own test.

### 4.2 Carbohydrate budget status (`test_carb_budget.py`)

The three thresholds, each tested on the value and one tenth of a percent either
side:

| Percent used | 69.9 | **70.0** | 70.1 | 89.9 | **90.0** | 90.1 | 99.9 | **100.0** | 100.1 |
|---|---|---|---|---|---|---|---|---|---|
| Status | comfortable | comfortable | on track | on track | on track | near limit | near limit | near limit | over budget |

A second, subtler boundary is tested too: classification uses the **rounded**
percentage. At a 200 g target, 200.01 g consumed is 100.005%, which rounds to
100.0 and is therefore *not* over budget. A test asserts the status always equals
`classify_carb_status(budget["percent_used"])` — the badge and the number can
never disagree.

### 4.3 Meal Balance Score component ramps (`test_scoring.py`)

Each of the five components is walked across its ramp:

| Component | 0 points | Half marks | 20 points |
|---|---|---|---|
| Protein | 0.0 g/100 kcal | 2.5 | ≥ 5.0 |
| Fibre | 0.0 g/100 kcal | 0.75 | ≥ 1.5 |
| Carbohydrate share | ≤ 15% or ≥ 75% | 27.5% / 65% | 40–55% |
| Sugar | ≥ 10.0 g/100 kcal | 6.0 | ≤ 2.0 |
| Sodium | ≥ 500 mg/100 kcal | 300 | ≤ 100 |

Plus the grade-band boundaries (85, 70, 55, 40 — on and one below each) and the
scoring energy floor (19.9 kcal unscored, 20.0 kcal scored).

### 4.4 Field bounds (`test_validation.py`)

Parameterised sweeps walk every entry in the bounds table in
`docs/REQUIREMENTS.md` §5 — name, email, password, age, height, weight, all
seven goals, all seven custom-food nutrients, serving size, page size and the
history window — each with its below / on / on / above quartet.

### 4.5 Dates (`test_validation.py`)

| Case | Result |
|---|---|
| Today | accepted |
| Yesterday | accepted |
| 365 days ago (the bound) | accepted |
| 366 days ago | rejected, `too_old` |
| Tomorrow | rejected, `in_future` |
| Leap day, month boundary | handled correctly in the history window |

### 4.6 Time (`test_throttle.py`)

The sliding window is half-open, `(now − window, now]`. A failure exactly
`window_seconds` old has expired; one second younger has not. Both are asserted,
without sleeping, by injecting `now`.

---

## 5. Equivalence-class partitioning

Where an input space divides into classes that behave identically, one
representative per class is tested rather than an arbitrary sample.

### Email addresses

| Class | Representatives | Expected |
|---|---|---|
| Well-formed | `simple@example.com`, `very.common@example.com`, `with+symbol@example.co.uk`, `with-dash@sub.domain.org`, `under_score@example.io`, `digits123@example.com` | accepted |
| No `@` | `plainaddress` | rejected |
| Missing local part | `@example.com` | rejected |
| Missing domain | `user@` | rejected |
| No top-level domain | `user@example` | rejected |
| Two `@` | `user@@example.com` | rejected |
| Contains whitespace | `user name@example.com`, `user@exam ple.com` | rejected |
| Empty | `""` | rejected |
| TLD too short | `a@b.c` | rejected |

### Passwords

| Class | Representative | Code |
|---|---|---|
| Valid | `Passw0rd1` | accepted |
| Empty | `""` | `required` |
| Too short | `short1` | `too_short` |
| Letters only | `alllettersonly` | `needs_letter`/`needs_digit` |
| Digits only | `12345678` | `needs_letter` |
| Too long | 130 characters | `too_long` |

### Enumerations

Every valid member of `meal_type`, `unit`, `sex`, `activity_level`, `goal_type`,
`dietary_preference` and `scope` is tested as an accepted class; invalid members
are tested by class of failure — wrong case (`Breakfast`), plausible-but-absent
(`brunch`, `supper`), empty, and `None`.

### Goal directions

`lose` / `maintain` / `gain` are tested as three classes with an asserted
*direction* (below, equal, above the expenditure) rather than three magic numbers.

---

## 6. Negative testing

319 tests supply input the application must refuse. They are grouped by the kind
of wrongness, because each kind has a different failure mode.

| Kind | Examples | Expected |
|---|---|---|
| Missing | absent required fields, empty payload, `{}` | 400, every missing field named |
| Malformed | `"abc"` for a number, `19-08-2026` for a date, non-JSON body, JSON array instead of object | 400 with a specific code |
| Out of range | quantity 0, −5, 5001; calorie goal 10 or 99999; age 5 or 200 | 400, message quoting the bound |
| Wrong type | boolean where a number is expected, `NaN`, `Infinity`, list, dict | 400 |
| Impossible combinations | sugar > carbohydrate, fibre > carbohydrate, macros summing past 100 g per 100 g, macros that cannot fit the calorie goal | 400 with a cross-field code |
| Non-existent | food id 999999, entry id 424242 | 404 |
| Not permitted | another user's entry, editing a library food, deleting a food in use | 404 / 403 / 409 |
| Hostile | 12 SQL payloads, 9 XSS payloads, forged and tampered session cookies, missing CSRF tokens | refused, with no side effect |

Two properties are asserted beyond the status code: a rejected write leaves the
stored data **unchanged**, and the error names the **offending field** rather
than failing generically.

---

## 7. Integration testing

`tests/integration/` exercises two or more layers together.

* **`test_models.py`** — password hashing and salting, `to_dict` never leaking
  the hash, cascade deletes (removing a user removes their profile, goals,
  entries and custom foods but not library foods), uniqueness, all schema
  `CHECK` constraints, and every derived model property.
* **`test_auth_api.py`** — registration, sign-in, sign-out, session cookie flags,
  and the HTML forms agreeing with the JSON API.
* **`test_foods_api.py`** — search ranking, pagination invariants (walking every
  page yields each food exactly once), custom-food lifecycle, per-user limits.
* **`test_entries_api.py`** — create, read, update, delete, with the derived
  nutrition checked after every mutation.
* **`test_dashboard_api.py`** — the assembled dashboard compared against the pure
  functions: `dashboard["carb_budget"] == carb_budget(goal, total)`, day totals
  equal the sum of meal totals equal the sum of entry values.
* **`test_history_api.py`** — window shape, gap handling, and agreement between
  the history series and the dashboard for the same date.
* **`test_seed_and_services.py`** — seeding idempotency, LIKE escaping,
  visibility filtering, profile and goal services.
* **`test_demo_data.py`** — the demo generator is deterministic and idempotent.

---

## 8. Functional / system testing

`tests/functional/` tests whole features the way a person would use them, through
real routes, real services and a real database — only the browser is replaced.

* **`test_user_journey.py`** — five complete scenarios: a new user's first
  session (register → profile → recommended goals → log three meals → check the
  dashboard → sign out); the carbohydrate budget walked through every status band
  and back; a custom food created, logged, edited and deleted; a week of logging
  appearing on the progress page; and two users proven independent.
* **`test_pages_and_errors.py`** — every page renders, every protected page
  redirects, every empty state explains itself, every error page is helpful, and
  the accessibility basics hold.
* **`test_requirements_traceability.py`** — one test per requirement, quoting it
  in the docstring. This is the regression gate.

---

## 9. Security testing

| File | Coverage |
|---|---|
| `test_authorization.py` | Insecure direct object reference on every identifier-taking endpoint, for entries and custom foods, via both the API and the HTML routes; a sweep asserting all 23 protected endpoints return 401 without a session; forged and tampered session cookies |
| `test_injection_and_xss.py` | 12 SQL payloads against search, filters, writes and login; 9 XSS payloads through food names, notes and the user's name; LIKE metacharacters proven literal; CSP asserted *and* the templates proven to comply with it |
| `test_csrf_and_headers.py` | CSRF on HTML forms and on the API, in the header and in the body, on POST/PUT/DELETE; six response headers on pages, API responses and error responses; cookie flags; password storage; login throttling |

Three tests are worth calling out as more than checkbox coverage:

**The CSP is verified against the templates, not just the header.** It is easy to
send `script-src 'self'` and then ship an inline `<script>` that browsers will
block. `test_no_inline_script_blocks_are_emitted` walks six rendered pages,
parses every `<script>` element, and fails if any has a body — a JSON data block
is allowed, executable code is not. A companion test scans for inline `onclick`,
`onload` and similar handlers.

**XSS escaping is asserted precisely.** Checking that `onerror=alert` is absent
from the page is wrong: once the angle brackets are entity-encoded, that
substring is harmless text. The real property is that the raw payload never
reaches the document intact *and* its escaped form does — so the user still sees
the text they typed. `assert_escaped` checks both halves.

**User enumeration is tested by comparing responses byte for byte.** "Wrong
password" and "unknown email" must produce identical JSON, not merely similar
prose.

---

## 10. Performance testing

Two kinds of assertion, for two different reasons.

**Wall-clock budgets** are deliberately generous — a shared machine is not a
benchmark rig. They catch order-of-magnitude regressions, not small drifts.

| Operation | Budget |
|---|---|
| Food search (full 265-food library) | 400 ms |
| Dashboard, empty or busy | 800 ms |
| History, 7 or 30 days | 1200 ms |
| Rendered page | 1500 ms |
| Scoring one meal | < 1 ms |
| Scaling one portion | < 0.2 ms |

**Query-count budgets** are tight, because they are hardware-independent and
catch the defect that actually matters:

| Operation | Budget | Why |
|---|---|---|
| Search | ≤ 4 queries | Must not vary with page size |
| Dashboard with 12 entries | ≤ 8 queries | Must not be one query per entry |
| History over 30 days | ≤ 8 queries | Must not be one query per day |
| Widening 7 → 30 → 90 days | ≤ 1 extra query | Must not scale with the window |

This is what found the real N+1 defect described in §12.

Additional checks: write time does not grow with the number of existing entries;
a single-letter search is not pathologically slower than a specific one; 60
sequential dashboard requests show no degradation.

---

## 11. End-to-end and regression testing

80 Selenium tests drive a real Chrome against a live server started in-process,
with CSRF **on** — the browser sends genuine tokens, so the protection is
exercised rather than bypassed.

**Structure.** All selectors live in `tests/e2e/pages.py`, a page object that
finds elements only by `data-testid` — an attribute that exists purely for
testing, so a CSS or copy change cannot break the suite by accident.

**Determinism.** Every interaction waits for an explicit condition; there are no
sleeps. Navigation waits for the previous `<html>` element to go **stale**, not
for `document.readyState`, which can still read "complete" for the page being
replaced. That single change removed the only flaky failure in the suite.

**Diagnostics.** A failing browser test writes a screenshot to
`tests/e2e/screenshots/` automatically.

**Coverage.**

| File | Scenarios |
|---|---|
| `test_auth_e2e.py` | Registration, sign-in, sign-out, protected routing, generic error messages, and a check that no page logs a JavaScript error |
| `test_meal_logging_e2e.py` | The add-food dialog (search, select, live preview, disabled submit), logging to all four meals, quantity and unit handling, editing, deleting with a confirmation dialog, the full carbohydrate-budget journey including going over, date navigation |
| `test_foods_and_history_e2e.py` | Search, filters, pagination, the custom-food lifecycle, profile and goals, the progress page including a chart-versus-table cross-check, and the theme toggle persisting across pages |

One test deserves particular mention: `test_the_chart_and_the_table_show_the_same_number`
reads the carbohydrate total from the dashboard, then the same day's value from
the history table, then the `data-value` attribute of the corresponding SVG bar,
and asserts all three agree. A chart that silently disagrees with its own data is
a real and easy defect; this makes it impossible to ship.

**Regression suite.** 221 tests carry the `regression` marker across the
functional, security and browser directories. `pytest -m regression` is the gate
to run before submitting.

---

## 12. Defects found by the test suite

These were found by writing tests, not by reading code. They are recorded because
"the tests found nothing" would be the least believable claim in this document.

### D-01 — N+1 query in the dashboard and history (performance)

*Found by* `test_the_dashboard_does_not_issue_one_query_per_entry`.

`MealEntry.food` was lazily loaded, so building a dashboard issued one extra
`SELECT` per entry: 15 queries for 12 entries, and it would have been 500 for a
heavy day. Wall-clock timing did not catch it — with 12 entries on SQLite it was
still fast. The **query-count** assertion caught it immediately.

*Fixed* by adding `joinedload(MealEntry.food)` in `entry_service`. Now 6 queries
regardless of entry count, and the same fix removed the equivalent problem from
the 30-day history.

### D-02 — Editing an entry silently moved it to today (correctness)

*Found by* `test_omitting_the_date_leaves_it_unchanged`.

`validate_entry_update` treated an absent `log_date` the same way `validate_entry`
does — as "today". Editing the quantity of a meal logged three days ago therefore
moved it to today, quietly corrupting the user's history.

*Fixed* by giving `clean_date` an explicit `default` parameter: absent on
**create** means today, absent on **update** means leave it alone. Both
behaviours now have their own unit test stating the distinction.

### D-03 — IFCT sodium was a thousand times too small (data)

*Found by* the build's own sanity report, then locked in by
`test_ifct_sodium_is_in_milligrams`.

The IFCT release publishes minerals in **grams** per 100 g, not milligrams. Cow
milk was importing as 0.0255 mg of sodium instead of 25.5 mg — an error that
would have made every sodium figure and every sodium score component meaningless.

*Fixed* with a documented unit conversion, verified against three published
figures (cow milk calcium 118 mg, sesame calcium 1283 mg, prawns sodium 849 mg).

### D-04 — Ghee and cooking oils imported as calorie-free (data)

*Found by* the Atwater energy cross-check in `build_dataset.py`.

IFCT leaves the energy cell empty for the pure fats and oils group, so ghee,
mustard oil and groundnut oil all arrived with 0 kcal per 100 g. A recipe
containing 10 g of ghee lost 90 kcal.

*Fixed* by a documented, rule-based correction: any row reporting zero energy
while reporting macronutrients has its energy filled in from its own macros by
Atwater 4/4/9. `test_ghee_and_oils_are_not_calorie_free` guards it.

### D-05 — One IFCT row inconsistent with its own macronutrients (data)

*Found by* the same cross-check.

Row `N001` (raw skinless chicken leg) publishes 1605 kJ while listing 19.4 g
protein and 12.6 g fat. The three neighbouring cuts with near-identical
composition publish 807–836 kJ, and Atwater on its own macros gives 801 kJ.

*Handled* as a documented erratum rather than silently shipped or silently
dropped: the correction and its justification are recorded in
`curation_ifct.py` and surfaced in the food's `source_ref`, so a reader can see
exactly what was changed and why.

### D-06 — Test-harness defect: two clients appeared to be the same user

*Found by* `test_two_users_may_each_have_a_food_with_the_same_name`, which failed
with a spurious 409 conflict.

Both test clients were resolving to the same signed-in user. The cause was in the
fixtures, not the application: Flask only pushes a new application context per
request when none is already active, and Flask-Login caches the resolved user on
`flask.g`. Because the `app` fixture kept a context pushed for the whole test,
every request shared one `g`, so the second sign-in overwrote the first.

*Why it matters:* this defect made **every authorisation test unsound**. They were
passing, but they were passing because both clients were the same user, which is
the opposite of what they claimed to prove. A false green is worse than a red.

*Fixed* by yielding the application with **no** context pushed and giving ORM-level
tests an explicit `app_ctx` fixture. The reasoning is written into `conftest.py`
so the next person does not reintroduce it.

---

## 13. Coverage

Statement and branch coverage of the `app/` package, from
`pytest --cov --cov-report=term-missing` (browser tests excluded, since they run
against a separate process):

| Module | Coverage |
|---|---|
| `app/core/nutrition.py` | 98.9% |
| `app/core/scoring.py` | 98.6% |
| `app/core/validation.py` | 94.7% |
| `app/core/goals.py`, `history.py`, `constants.py` | 100% |
| `app/models.py` | 100% |
| `app/services/` | 94.9% – 98.9% |
| `app/blueprints/api.py` | 98.4% |
| `app/blueprints/auth.py` | 92.7% |
| `app/blueprints/pages.py` | 85.5% |
| `app/security.py` | 95.4% |
| **Total** | **94.7%** |

The uncovered remainder is mostly defensive: the unexpected-exception handler,
the SQLite `PRAGMA` callback, CLI command bodies, and a few error branches in
page routes that the browser suite exercises but the coverage run does not see.

**Coverage is reported, not targeted.** A number here says which lines ran, not
whether the behaviour is right. The boundary and property tests are the evidence
of correctness; coverage is only a check that no substantial branch went
completely unexercised.

---

## 14. Test data

| Source | Contents | Used by |
|---|---|---|
| `tests/fixtures/foods_test.csv` | 36 foods drawn from the shipped library, chosen so tests can refer to them by stable name | every test using the `app` fixture |
| `data/foods.csv` | the whole 265-food library | `full_app`, performance tests, browser tests |
| `tests/conftest.py` | `STANDARD_PROFILE`, `STANDARD_GOALS`, user and entry factories | everywhere |
| `app/demo.py` | a seeded, deterministic week of meals | the demo account, manual review |

Fixture design:

| Fixture | Scope | Purpose |
|---|---|---|
| `app` | function | Isolated in-memory database, 36 foods, **no context pushed** (see D-06) |
| `security_app` | function | Same, with CSRF and throttling enabled |
| `app_ctx` | function | An application context, for tests that use the ORM directly |
| `full_app` | session | Temp-file database with the whole library |
| `auth_client` / `second_client` | function | Signed-in clients for two different users |
| `foods` | function | `{name: id}` as plain data, safe to use outside a context |
| `logger` | function | Log an entry and return it, asserting the write succeeded |
| `live_server`, `driver`, `page`, `signed_in` | session / function | The browser stack |

---

## 15. What is not covered

Stated plainly, because knowing the gaps is part of a testing report.

* **Concurrency.** All tests are single-threaded. Two browser tabs writing the
  same day at the same moment is untested; SQLite and one process make it
  unlikely to matter at this scope, but it is a real gap.
* **Cross-browser.** The browser suite runs on Chrome only. The interface uses no
  Chrome-only feature (`<dialog>` is the newest thing in it, and it degrades),
  but that is an argument, not evidence.
* **Accessibility beyond the basics.** Language, titles, skip link, labels, text
  alternatives, table twins for charts and non-colour-alone status are tested. A
  full WCAG audit, screen-reader testing and keyboard-only traversal are not.
* **Load and soak.** The performance tests are single-client. There is no
  concurrent-user load test and no long-running soak test.
* **Nutritional accuracy beyond spot checks.** Thirteen well-known values are
  asserted against published figures, and structural checks (Atwater, cross-field
  rules, ranges) run over all 265 rows. Verifying every number against its source
  by hand was out of scope.
* **Migrations.** The schema is created with `create_all`. There is no migration
  tool, so schema evolution is untested.
* **Email delivery and password reset.** Neither feature exists, so neither is
  tested; a password reset would need an email path that is out of scope here.

---

## 16. How to reproduce the results

```bash
pip install -r requirements-dev.txt
python manage.py bootstrap --demo

python scripts/smoke.py                 # 54 checks, end to end, ~5 s
pytest --ignore=tests/e2e -q            # 1229 tests, ~100 s
pytest -m e2e -q                        # 80 browser tests, ~145 s
pytest --cov --cov-report=html          # coverage → reports/coverage/index.html
pytest -m regression -q                 # the release gate
python data/build_dataset.py --strict   # rebuild and re-validate the food data
```
