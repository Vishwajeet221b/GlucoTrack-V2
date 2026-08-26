# Requirements

This document states what GlucoTrack must do, in a form that can be verified.
Each requirement has an identifier, a testable statement, and the test that
demonstrates it. The traceability table at the end maps every requirement to at
least one automated test.

---

## 1. Scope

### 1.1 In scope

GlucoTrack is a personal food-logging application. A user records what they eat,
and the application reports the nutritional consequence against goals they have
set, with particular emphasis on carbohydrate.

### 1.2 Explicitly out of scope

The following were considered and deliberately excluded, to keep the project the
size of a coursework deliverable and to keep every calculation verifiable:

* machine learning or AI of any kind, including recommendations
* food photograph recognition and barcode scanning
* social features, sharing, or any multi-user interaction
* payments, subscriptions or accounts beyond a single personal login
* wearable, fitness-tracker or health-platform integration
* medical diagnosis, treatment, insulin dosing or clinical decision support
* live calls to any external nutrition API at runtime

### 1.3 Users

There is one class of user: a person tracking their own food. There is no
administrator role, and no user can see another user's data.

---

## 2. Functional requirements

### Accounts, profile and goals

| ID | Requirement | Acceptance criteria |
|---|---|---|
| **FR-01** | A visitor can create an account with a name, email address and password. | Registration succeeds with valid input and returns the new account; the email must be unique and syntactically valid; the password must be at least 8 characters and contain a letter and a digit. |
| **FR-02** | A registered user can sign in and sign out. | Correct credentials establish a session; signing out ends it; protected resources are unreachable before signing in and after signing out. |
| **FR-03** | Credentials are never stored or transmitted in plain text. | The stored value is a salted hash produced by a recognised key-derivation function; the plaintext appears in no response body, page or log. |
| **FR-04** | A user can maintain a nutrition profile. | Age, sex, height, weight, activity level, weight goal and dietary preference can be saved and re-read; each value is bounds-checked. |
| **FR-05** | A user can define daily nutrition goals. | Daily targets for calories, carbohydrate, protein, fat, sugar, fibre and sodium can be saved and re-read, each within its documented range. |
| **FR-06** | The application can recommend goals from the profile. | Given a complete profile, the application produces a calorie target using the Mifflin-St Jeor equation and an activity factor, splits it into macronutrients, and explains how it got there. The user may accept or ignore it. |

### Food database

| ID | Requirement | Acceptance criteria |
|---|---|---|
| **FR-07** | A user can search the food database by name or category. | A search term returns matching foods ranked most-literal-first; results are paginated; an unmatched term returns an empty result set, not an error. |
| **FR-08** | Food details show nutrition per serving and per 100 g, plus provenance. | The detail view shows all seven nutrients on both bases, the serving description and gram weight, and the source record the values came from. |
| **FR-09** | The food database is local. | The application performs no network call to a nutrition service at any point; the library is loaded from a file that ships with the project. |
| **FR-10** | A user can create a custom food. | A food can be added with a name, category, serving description, serving size and the seven nutrients per 100 g, then edited and deleted. |
| **FR-11** | Custom foods are private. | A custom food is visible, editable and loggable only by its owner; another user cannot see it in search results or reach it by identifier. |
| **FR-12** | Shared library foods cannot be modified. | Attempting to edit or delete a library food is refused for every user. |

### Meal logging

| ID | Requirement | Acceptance criteria |
|---|---|---|
| **FR-13** | Food can be logged to breakfast, lunch, dinner or a snack. | Each of the four meal types accepts entries and reports them separately. |
| **FR-14** | Quantities can be given in grams or in servings. | Both units are accepted; a serving is converted using the food's serving size in grams. |
| **FR-15** | Nutrition is calculated from the quantity and the food's per-100 g values. | For a quantity *q* resolving to *g* grams, each nutrient equals `per_100g × g / 100`. Doubling the quantity doubles every nutrient. |
| **FR-16** | A logged entry can be edited. | Quantity, unit, meal and date can all be changed; every derived figure updates accordingly; an invalid edit leaves the entry untouched. |
| **FR-17** | A logged entry can be deleted. | The entry disappears from the day, and the daily totals fall by exactly its contribution. |
| **FR-18** | Entries can be backdated but not postdated. | A date up to 365 days in the past is accepted; a future date is rejected with an explanatory message. |

### Daily dashboard

| ID | Requirement | Acceptance criteria |
|---|---|---|
| **FR-19** | The dashboard totals all seven nutrients for a chosen date. | The day's totals equal the sum of the meal totals, which equal the sum of the entry values. |
| **FR-20** | The dashboard compares each total against its goal. | Each nutrient shows consumed, goal, percentage and remaining. Calories, carbohydrate, fat, sugar and sodium are treated as limits; protein and fibre as targets to reach. |
| **FR-21** | The daily carbohydrate budget shows target, consumed, percent used and remaining. | All four figures are present and mutually consistent; a status band is derived from the percentage. |
| **FR-22** | Exceeding the carbohydrate target is reported as an overshoot. | Remaining never goes below zero; the amount over is reported separately; the status becomes "over budget". |
| **FR-23** | A Meal Balance Score is produced for each meal and for the whole day. | An integer from 0 to 100, or an explicit "not enough data" state below the energy floor. |
| **FR-24** | The Meal Balance Score is transparent, rule-based and deterministic. | The five components, their measurements, their targets and their points are all exposed; the same input always gives the same score; no model or randomness is involved. |
| **FR-25** | The user can move between dates. | Any date within the allowed range can be viewed; a future date is refused. |

### History

| ID | Requirement | Acceptance criteria |
|---|---|---|
| **FR-26** | A seven-day history of daily totals is available. | The window contains exactly seven consecutive dates ending on the chosen day. |
| **FR-27** | Days with no entries appear as gaps. | Unlogged days are present in the series with zero totals and are marked as unlogged; averages are taken over logged days only. |
| **FR-28** | History is visualised and also tabulated. | Charts are shown for carbohydrate and macronutrients, and every value in them is also present in a data table. |
| **FR-29** | The history summarises progress against goals. | Daily averages per nutrient, the number of days logged and the number of days inside the carbohydrate budget are reported. |

---

## 3. Non-functional requirements

| ID | Requirement | Acceptance criteria |
|---|---|---|
| **NFR-01** | Invalid input is rejected with a clear, field-level message. | Every rejection names the field, carries a stable machine-readable code and a sentence written for a person; all problems in a payload are reported together. |
| **NFR-02** | Every empty state explains what to do next. | An empty day, empty meal, empty search, empty history and unscored meal each render explanatory text and, where useful, an action. |
| **NFR-03** | A user can read and modify only their own records. | Every identifier-taking endpoint refuses another user's record. A record belonging to someone else is indistinguishable from one that does not exist. |
| **NFR-04** | Authentication is required for all personal data. | Every page and endpoint that touches user data returns a redirect (HTML) or 401 (API) without a session. |
| **NFR-05** | The application resists the common web attacks in its threat model. | SQL injection, cross-site scripting, cross-site request forgery, session forgery, user enumeration and credential brute-forcing are each defended and each tested. |
| **NFR-06** | Nutrition calculations are independently testable. | The calculation core imports no web framework and no database library, and can be exercised without an application context. |
| **NFR-07** | Every food is traceable to a published source. | Each row records its source table and the specific record within it; any correction applied during the build is recorded on the row. |
| **NFR-08** | The interface is responsive and usable on a phone. | Layouts reflow to a single column below 860 px; controls remain reachable; charts scale. |
| **NFR-09** | The interface does not rely on colour alone. | Every status is accompanied by text; every chart is paired with an equivalent table; images carry text alternatives. |
| **NFR-10** | Common operations stay responsive as data grows. | Search, dashboard and history stay within documented time budgets, and their query counts do not grow with the number of foods, entries or days. |
| **NFR-11** | The application runs with no external services. | A clean checkout runs after `pip install` and one bootstrap command; no network access is needed at runtime. |

---

## 4. Business rules

These are the rules the calculations implement. They are stated here so the
tests have a specification to check against rather than checking the code
against itself.

### BR-01 Nutrition basis
All nutrition is stored per 100 g of edible portion. Every other figure is
derived from it.

### BR-02 Quantity conversion
```
grams = quantity                       when unit = "g"
grams = quantity × serving_size_g      when unit = "serving"
```
Bounds: quantity 0.1–5000 g, or 0.1–50 servings; a servings quantity that
resolves to more than 5000 g is rejected.

### BR-03 Nutrient scaling
```
nutrient = per_100g_value × grams / 100
```
Displayed values are rounded to one decimal place. Aggregations sum unrounded
values and round once, so repeated rounding cannot accumulate.

### BR-04 Carbohydrate budget
```
percent_used = round(consumed / target × 100, 1)
remaining    = max(0, target − consumed)
over_by      = max(0, consumed − target)
```
Status bands, classified on the **rounded** percentage so the badge always agrees
with the number beside it:

| Percent used | Status |
|---|---|
| 0 to 70 | comfortable |
| above 70 to 90 | on track |
| above 90 to 100 | near limit |
| above 100 | over budget |

### BR-05 Meal Balance Score
Five components, 20 points each, all measured per 100 kcal so that portion size
does not change the score. Points ramp linearly between the two reference values.

| Component | Measure | 20 points | 0 points |
|---|---|---|---|
| Protein adequacy | g protein per 100 kcal | ≥ 5.0 | 0.0 |
| Fibre adequacy | g fibre per 100 kcal | ≥ 1.5 | 0.0 |
| Carbohydrate share | % of macronutrient energy from carbohydrate | 40–55 | ≤ 15 or ≥ 75 |
| Sugar restraint | g sugar per 100 kcal | ≤ 2.0 | ≥ 10.0 |
| Sodium restraint | mg sodium per 100 kcal | ≤ 100 | ≥ 500 |

Grades: ≥ 85 Excellent, ≥ 70 Good, ≥ 55 Fair, ≥ 40 Limited, otherwise Poor.
A meal below 20 kcal is not scored; the per-100-kcal densities stop being
meaningful there.

### BR-06 Recommended goals
Mifflin-St Jeor resting rate → multiply by the activity factor → adjust by
−15% to lose or +10% to gain → clamp to 1200–4500 kcal → round to the nearest 10.
Macronutrients at 45% / 20% / 35% of energy (carbohydrate / protein / fat), fibre
at 14 g per 1000 kcal, free sugars at 10% of energy, sodium at 2000 mg.

### BR-07 Goal consistency
Sugar and fibre are parts of carbohydrate, so neither goal may exceed the
carbohydrate goal. The macronutrient goals must account for between 50% and 135%
of the calorie goal — wide enough for a low-carbohydrate or high-protein plan,
narrow enough to catch a goal set that cannot physically fit.

### BR-08 Custom food consistency
Per 100 g: sugar ≤ carbohydrate, fibre ≤ carbohydrate, and
carbohydrate + protein + fat ≤ 100 g. A stated energy value more than 30% away
from the macronutrients produces a **warning**, not a rejection — alcohol,
polyols and label rounding all make small mismatches legitimate.

### BR-09 Dates
A meal may be logged for today or up to 365 days in the past, never for a future
date.

### BR-10 Food ownership
A food with no owner is a shared library food: readable by everyone, writable by
nobody. A food with an owner is private to that user.

---

## 5. Input bounds

Every numeric and textual bound in one place. The boundary-value tests in
`tests/unit/test_validation.py` walk this table.

| Field | Lower bound | Upper bound |
|---|---|---|
| Name | 2 characters | 80 characters |
| Email address | 5 characters | 120 characters |
| Password | 8 characters | 128 characters |
| Age | 13 years | 120 years |
| Height | 90 cm | 250 cm |
| Weight | 25 kg | 400 kg |
| Goal: calories | 800 kcal | 6000 kcal |
| Goal: carbohydrate | 20 g | 1000 g |
| Goal: protein | 10 g | 500 g |
| Goal: fat | 10 g | 400 g |
| Goal: sugar | 0 g | 500 g |
| Goal: fibre | 5 g | 200 g |
| Goal: sodium | 200 mg | 10000 mg |
| Entry quantity (grams) | 0.1 g | 5000 g |
| Entry quantity (servings) | 0.1 | 50 |
| Entry date | 365 days ago | today |
| Entry note | — | 200 characters |
| Food name | 2 characters | 80 characters |
| Serving size | 0.1 g | 2000 g |
| Food: calories / 100 g | 0 kcal | 900 kcal |
| Food: carbohydrate, protein, fat, sugar, fibre / 100 g | 0 g | 100 g |
| Food: sodium / 100 g | 0 mg | 40000 mg |
| Search term | — | 60 characters |
| Results per page | 1 | 50 |
| History window | 1 day | 90 days |
| Custom foods per user | — | 200 |
| Entries per day | — | 60 |

Bounds are **inclusive**: a value exactly on the bound is accepted.

---

## 6. Traceability

Every requirement maps to at least one automated test. The primary evidence is
`tests/functional/test_requirements_traceability.py`, where one test corresponds
to one requirement and quotes it in its docstring.

| Requirement | Primary test | Supporting suites |
|---|---|---|
| FR-01 | `test_fr01_a_visitor_can_create_an_account` | `tests/integration/test_auth_api.py::TestRegistration` |
| FR-02 | `test_fr02_a_registered_user_can_sign_in_and_out` | `tests/e2e/test_auth_e2e.py` |
| FR-03 | `test_fr03_passwords_are_stored_only_as_hashes` | `tests/security/test_csrf_and_headers.py::TestPasswordHandling` |
| FR-04 | `test_fr04_a_user_can_maintain_a_nutrition_profile` | `tests/unit/test_validation.py::TestProfile` |
| FR-05 | `test_fr05_a_user_can_define_daily_nutrition_goals` | `tests/unit/test_validation.py::TestGoals` |
| FR-06 | `test_fr06_goals_can_be_recommended_from_the_profile` | `tests/unit/test_goals.py` |
| FR-07 | `test_fr07_a_user_can_search_the_local_food_database` | `tests/integration/test_foods_api.py::TestSearch` |
| FR-08 | `test_fr08_food_details_show_per_serving_and_per_100g` | `tests/integration/test_foods_api.py::TestFoodDetail` |
| FR-09 | `test_fr09_the_database_is_local_and_needs_no_external_api` | `tests/unit/test_dataset_integrity.py` |
| FR-10 | `test_fr10_a_user_can_create_a_custom_food` | `tests/e2e/test_foods_and_history_e2e.py::TestCustomFoods` |
| FR-11 | `test_fr11_custom_foods_are_private_to_their_owner` | `tests/security/test_authorization.py::TestCustomFoodOwnership` |
| FR-12 | `TestSharedLibraryIsReadOnly` | `tests/integration/test_foods_api.py` |
| FR-13 | `test_fr12_food_can_be_logged_to_each_of_the_four_meals` | `tests/e2e/test_meal_logging_e2e.py` |
| FR-14 | `test_fr13_nutrition_is_calculated_from_quantity_and_serving_size` | `tests/unit/test_nutrition_scaling.py` |
| FR-15 | `test_fr13_nutrition_is_calculated_from_quantity_and_serving_size` | `tests/unit/test_nutrition_scaling.py::TestScalePer100g` |
| FR-16 | `test_fr14_entries_can_be_edited` | `tests/integration/test_entries_api.py::TestUpdate` |
| FR-17 | `test_fr15_entries_can_be_deleted` | `tests/integration/test_entries_api.py::TestDelete` |
| FR-18 | `test_fr16_entries_can_be_backdated_but_not_postdated` | `tests/unit/test_validation.py::TestEntry` |
| FR-19 | `test_fr17_the_dashboard_totals_every_tracked_nutrient` | `tests/integration/test_dashboard_api.py` |
| FR-20 | `test_fr18_the_dashboard_compares_totals_with_goals` | `tests/unit/test_carb_budget.py::TestNutrientProgress` |
| FR-21 | `test_fr19_the_carbohydrate_budget_reports_all_four_figures` | `tests/unit/test_carb_budget.py` |
| FR-22 | `test_fr20_the_budget_reports_an_overshoot` | `tests/e2e/test_meal_logging_e2e.py::TestCarbohydrateBudget` |
| FR-23 | `test_fr21_a_meal_balance_score_is_produced_for_each_meal_and_the_day` | `tests/unit/test_scoring.py` |
| FR-24 | `test_fr22_the_score_is_transparent_and_deterministic` | `tests/unit/test_scoring.py::TestScoreComposition` |
| FR-25 | `TestDateNavigation` | `tests/integration/test_dashboard_api.py::TestDateHandling` |
| FR-26 | `test_fr23_seven_days_of_history_are_available` | `tests/unit/test_history.py` |
| FR-27 | `test_fr24_days_without_data_still_appear_in_the_window` | `tests/unit/test_history.py::TestBuildSeries` |
| FR-28 | `test_fr25_the_history_is_visualised_and_tabulated` | `tests/e2e/test_foods_and_history_e2e.py::TestProgressPage` |
| FR-29 | `TestPopulatedHistory` | `tests/integration/test_history_api.py` |
| NFR-01 | `test_nfr01_invalid_input_is_rejected_with_a_field_level_message` | `tests/unit/test_validation.py::TestErrorContract` |
| NFR-02 | `test_nfr02_every_empty_state_is_explained` | `tests/functional/test_pages_and_errors.py::TestEmptyStates` |
| NFR-03 | `test_nfr03_a_user_can_only_reach_their_own_data` | `tests/security/test_authorization.py` |
| NFR-04 | `test_nfr04_protected_pages_require_a_session` | `tests/security/test_authorization.py::TestEveryProtectedEndpoint` |
| NFR-05 | `test_nfr05_responses_carry_hardening_headers` | `tests/security/` (whole directory) |
| NFR-06 | `test_nfr06_the_calculation_core_has_no_framework_dependencies` | `tests/unit/` (whole directory) |
| NFR-07 | `test_nfr07_the_food_database_is_traceable_to_published_sources` | `tests/unit/test_dataset_integrity.py` |
| NFR-08 | manual review with `scripts/shots.py --out …` at 430 px | `tests/functional/test_pages_and_errors.py` |
| NFR-09 | `test_status_is_never_communicated_by_colour_alone` | `TestAccessibilityBasics` |
| NFR-10 | `tests/performance/test_performance.py` | query-count budgets throughout |
| NFR-11 | `scripts/smoke.py` | `python manage.py bootstrap` in a clean checkout |
