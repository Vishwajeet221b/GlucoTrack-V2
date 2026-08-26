# The food database

GlucoTrack ships with its own food database. It is built once from two published
composition tables, committed as `data/foods.csv`, and loaded into SQLite at
setup. **The running application never contacts a nutrition service.**

---

## 1. What ships

265 foods, each with seven nutrients per 100 g of edible portion, a serving
description, a serving weight in grams, a category, and a reference to the exact
source record it came from.

| Source | Foods | What it contributes |
|---|---:|---|
| USDA SR28 | 121 | Common international foods: grains, breads, dairy, meat, fish, fruit, vegetables, nuts, oils, drinks, snacks, a few prepared dishes |
| IFCT 2017 | 101 | Indian ingredients: dals, millets, atta, paneer, ghee, Indian vegetables and fruits, spices, regional fish and meat |
| Recipe-derived | 43 | Indian composite dishes computed from IFCT and USDA ingredients |

By category:

| Category | Count | | Category | Count |
|---|---:|---|---|---:|
| Vegetables | 46 | | Snacks & Sweets | 11 |
| Indian Dishes | 41 | | Beverages | 9 |
| Fruits | 29 | | Meat & Poultry | 9 |
| Grains & Cereals | 23 | | Oils & Fats | 8 |
| Condiments & Spices | 21 | | Fish & Seafood | 7 |
| Legumes & Pulses | 19 | | Breads & Bakery | 5 |
| Dairy & Eggs | 18 | | Prepared Dishes | 5 |
| Nuts & Seeds | 14 | | | |

---

## 2. Sources

### 2.1 USDA SR28

**USDA National Nutrient Database for Standard Reference, Release 28** — U.S.
Department of Agriculture, Agricultural Research Service, Nutrient Data
Laboratory, September 2015.

Shipped as `data/sources/usda_sr28_ABBREV.txt` (8,789 foods, abbreviated
nutrient file) and `data/sources/usda_sr28_FOOD_DES.txt` (long descriptions and
food-group codes), in the original caret-delimited USDA format. Obtained from
the MIT-licensed npm redistribution `fda-nutrient-database@1.0.2`. The underlying
data is a work of the U.S. federal government and is in the public domain.

### 2.2 IFCT 2017

**Indian Food Composition Tables 2017** — National Institute of Nutrition,
Indian Council of Medical Research, Hyderabad.

Shipped as `data/sources/ifct2017_compositions.csv` (542 foods, 421 columns),
the machine-readable release published as `@ifct2017/compositions@2.0.9` under
the MIT licence.

Both licence files are copied into `data/sources/` alongside the data.

---

## 3. How the shipped table is built

```
data/sources/usda_sr28_ABBREV.txt   ─┐
data/sources/usda_sr28_FOOD_DES.txt ─┴→ sr28.py ──┐
                                                   ├→ build_dataset.py → data/foods.csv
data/sources/ifct2017_compositions.csv → ifct.py ──┘
                                                   ↑
              curation_usda.py · curation_ifct.py · curation_recipes.py
```

```bash
python data/build_dataset.py            # regenerate data/foods.csv
python data/build_dataset.py --strict   # non-zero exit if anything is unresolved
```

### 3.1 Curation

Neither source is usable as-is: SR28 has 8,789 entries including hundreds of
branded variants, and IFCT lists 21 varieties of brinjal. Three curation files
name the foods to include:

* **`curation_usda.py`** — each entry gives a display name, a category, one or
  more candidate description token-lists (the first that matches wins, so small
  wording differences do not break the build), and a household serving.
* **`curation_ifct.py`** — each entry gives an exact IFCT food code, so the
  selection is deterministic rather than fuzzy.
* **`curation_recipes.py`** — composite dishes, described below.

If a curated entry resolves to nothing, the build prints it under
`UNRESOLVED CURATION ENTRIES` and `--strict` fails. Silent omission is not
possible.

### 3.2 Normalisations

Four conversions are applied so that every row means the same thing.

**Energy: kilojoules → kilocalories.** IFCT publishes energy in kJ. Converted
with the exact SI factor, 4.184 kJ per kcal. Verified: milled rice 1491 kJ →
356.4 kcal, which is the value IFCT itself prints.

**Carbohydrate: available → total.** IFCT publishes *available* carbohydrate,
which excludes dietary fibre. USDA and nutrition labels publish *total*
carbohydrate, which includes it. Since the whole application is carbohydrate-
aware, mixing the two conventions would have been a serious defect, so fibre is
added back to every IFCT row:

```
total_carbohydrate = available_carbohydrate + dietary_fibre
```

Verified on milled rice: 78.24 + 2.81 = 81.05 g, which reconciles with its water,
protein, fat and ash to 100 g.

*Consequence, stated because it matters:* GlucoTrack's carbohydrate budget counts
**total** carbohydrate, the number on a nutrition label. Net carbohydrate (total
minus fibre) is shown separately on the dashboard.

**Minerals: grams → milligrams.** The IFCT release publishes minerals in grams
per 100 g. Sodium is multiplied by 1000. Verified against three published IFCT
figures: cow milk calcium 0.118 → 118 mg, sesame seed calcium 1.283 → 1283 mg,
prawns sodium 0.849 → 849 mg. Without this conversion every sodium value would
have been a thousand times too small (defect D-03 in `TESTING.md`).

**Missing fibre and sugar in USDA.** SR28 leaves `Fiber_TD` and `Sugar_Tot`
blank for foods where the nutrient was never analysed because it is known to be
negligible — meats, fish, eggs, pure fats. Requiring them would have excluded
chicken breast and salmon from the database. They are imputed as `0.0`, and the
imputation is recorded on the parsed record. The five *core* values (energy,
protein, fat, carbohydrate, sodium) are never imputed: a row missing any of them
is dropped.

### 3.3 Recipe-derived dishes

Neither source contains cooked composite dishes, which is exactly what a meal
tracker needs — nobody logs "wheat flour, atta", they log a roti.

Rather than invent numbers, each of the 43 dishes is declared as a standard
household recipe: a list of ingredient references with raw edible weights in
grams, plus the weight of the finished dish. The build sums the ingredient
nutrients and divides by the yield:

```
per_100g_of_dish = Σ(ingredient_per_100g × ingredient_grams / 100) × 100 / yield_g
```

`yield_g` encodes cooking water gain (rice roughly triples; dal is mostly water)
or loss (a dry sabzi, a roti). Worked example, chapati:

| Ingredient | Grams | Source |
|---|---:|---|
| Wheat flour, atta | 30 | IFCT A019 |
| Groundnut oil | 1 | IFCT T005 |
| Salt | 0.25 | USDA 02047 |
| **Yield** | **40 g** (one chapati) | standard recipe |

Every ingredient is itself a row in a published table, so every derived value
traces back to measured data. The full ingredient list and yield are written into
the food's `source_ref` and shown on its detail page.

**Limitation, stated plainly:** a recipe-derived dish is an estimate. A home
cook's dal will differ from the standard recipe used here. These rows are marked
`Recipe (IFCT 2017 / USDA SR28)` so a user can tell them from measured values,
and any user can create a custom food with their own numbers.

---

## 4. Validation during the build

`build_dataset.py` refuses to pass `--strict` if any check fails. Every check is
re-asserted against the committed file by
`tests/unit/test_dataset_integrity.py`, so a bad rebuild fails the test suite and
not only the person who ran the build.

| Check | Rule |
|---|---|
| Uniqueness | No duplicate `external_id`; no duplicate name (case-insensitive) |
| Completeness | Name, external id, source, source reference and serving description all present |
| Categories | Every category is one of the sixteen known categories |
| Ranges | Nutrients non-negative; macros ≤ 100 g per 100 g; energy ≤ 900 kcal per 100 g; serving size 0 < s ≤ 2000 g |
| Cross-field | Sugar ≤ carbohydrate; fibre ≤ carbohydrate |
| Energy | Atwater cross-check (below) |
| Usability | Every food is scorable or explicitly below the scoring floor; one serving is a plausible portion |

### The Atwater cross-check

Energy is recomputed from the macronutrients and compared with the published
value. **Fibre is subtracted first**, because both source tables derive energy
from *available* carbohydrate:

```
available     = max(0, carbohydrate − fibre)
atwater_kcal  = available × 4 + protein × 4 + fat × 9
ratio         = atwater_kcal / published_kcal        must be 0.75 … 1.25
```

The tolerance is wide because both tables use food-specific Atwater and Jones
factors rather than the generic 4/4/9. Rows below 40 kcal are skipped (the ratio
is meaningless there), and one row is exempt:

* **Beer, regular** — ethanol supplies about 7 kcal per gram and is not one of
  the tracked macronutrients, so the check cannot reconcile it.

This check found both data defects below.

---

## 5. Documented source corrections

Two corrections are applied. Both are recorded in code with their justification,
and both are surfaced in the affected food's `source_ref`, so nothing is silently
altered.

### C-01 — Zero energy for pure fats and oils

IFCT leaves the energy cell empty for the fats and oils group (T001–T014), so
ghee, mustard oil, groundnut oil and vanaspati all imported as **0 kcal per
100 g**. A recipe containing 10 g of ghee lost 90 kcal.

**Correction, applied as a rule rather than a per-food guess:** any row reporting
zero energy while reporting macronutrients has its energy filled in from its own
macros by Atwater 4/4/9. For a 100% fat row that gives 900 kcal per 100 g, which
is the correct value. Guarded by `test_ghee_and_oils_are_not_calorie_free`.

### C-02 — One row inconsistent with its own macronutrients

IFCT row **N001** (chicken, poultry, leg, skinless) publishes **1605 kJ**
(383 kcal) per 100 g while listing 67.6 g water, 19.4 g protein and 12.6 g fat.

That is not consistent with the row's own data:

| Row | Water | Protein | Fat | Published energy |
|---|---:|---:|---:|---:|
| N001 leg, skinless | 67.61 | 19.44 | 12.64 | **1605 kJ** |
| N002 thigh, skinless | 67.58 | 18.18 | 14.23 | 836 kJ |
| N004 wing, skinless | 67.48 | 17.42 | 13.81 | 807 kJ |

Atwater on N001's own macros gives 801 kJ, in line with its neighbours.

**Correction:** the energy value is replaced with **801 kJ**, derived by Atwater
4/4/9 from that row's own protein and fat. The correction and this justification
are written in `data/curation_ifct.py` and appended to the food's `source_ref`.

The alternatives were worse: shipping 383 kcal would have made every chicken
dish wrong, and dropping the row would have removed chicken curry and biryani
from the database without explanation.

---

## 6. The output file

`data/foods.csv`, one row per food:

| Column | Meaning |
|---|---|
| `external_id` | Stable identifier: `usda-09040`, `ifct-a015`, `recipe-chapati-roti-whole-wheat` |
| `name` | Display name |
| `category` | One of the sixteen categories |
| `source` | `USDA SR28`, `IFCT 2017` or `Recipe (IFCT 2017 / USDA SR28)` |
| `source_ref` | The exact source record, plus any correction or recipe breakdown |
| `serving_description` | Household measure: "1 chapati", "1 katori (150 g)", "1 cup" |
| `serving_size_g` | That measure in grams |
| `calories` | kcal per 100 g |
| `carbs_g` | Total carbohydrate (including fibre) per 100 g |
| `protein_g`, `fat_g`, `sugar_g`, `fiber_g` | Grams per 100 g |
| `sodium_mg` | Milligrams per 100 g |

`external_id` is what makes seeding **idempotent**: `seed_service` matches on it,
so running the seed again updates rows in place instead of duplicating them, and
custom foods (which have an owner and no `external_id`) are never touched.

Sample rows:

| Name | Source | Serving | kcal | Carb | Prot | Fat | Sugar | Fibre | Na |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| Banana, raw | USDA SR28 | 1 medium (118 g) | 89.0 | 22.8 | 1.1 | 0.3 | 12.2 | 2.6 | 1 |
| Rice, white, raw (milled) | IFCT 2017 | 1 cup uncooked (185 g) | 356.4 | 81.0 | 7.9 | 0.5 | 0.7 | 2.8 | 2.3 |
| Chapati / roti (whole wheat) | Recipe | 1 chapati (40 g) | 262.7 | 56.6 | 7.9 | 3.6 | 1.4 | 8.5 | 244 |
| Paneer | IFCT 2017 | 1 piece (50 g) | 257.9 | 12.4 | 18.9 | 14.8 | 11.6 | 0.0 | 18 |
| Dal tadka (toor dal) | Recipe | 1 katori (200 g) | 65.3 | 9.5 | 2.9 | 2.3 | 0.8 | 1.5 | 159 |

---

## 7. Verification

Thirteen well-known values are asserted against published figures in
`tests/unit/test_dataset_integrity.py`, so a future rebuild cannot silently
change a food everyone knows:

| Food | Nutrient | Expected | Tolerance |
|---|---|---:|---:|
| Banana, raw | calories | 89 kcal | ±1 |
| Banana, raw | carbohydrate | 22.8 g | ±0.5 |
| Apple, raw, with skin | calories | 52 kcal | ±1 |
| Almonds | calories | 579 kcal | ±2 |
| Almonds | fat | 49.9 g | ±0.5 |
| Olive oil | fat | 100 g | ±0.5 |
| Sugar, granulated | carbohydrate | 100 g | ±0.5 |
| Salt, table | sodium | 38758 mg | ±10 |
| Chicken breast, roasted | protein | 31 g | ±0.5 |
| Rice, white, raw (milled) | calories | 356.4 kcal | ±1 |
| Atta (whole wheat flour) | fibre | 11.4 g | ±0.5 |
| Ghee | fat | 100 g | ±0.5 |
| Paneer | protein | 18.9 g | ±0.5 |

Alongside them, structural assertions run over all 265 rows (ranges, cross-field
rules, the Atwater check, category membership, provenance presence), plus
required-food checks so a curation change cannot quietly drop chapati or dal.

---

## 8. Extending the database

To add foods to the shared library:

1. Add an entry to `curation_usda.py` (description tokens) or
   `curation_ifct.py` (an IFCT food code), or a recipe to
   `curation_recipes.py`.
2. Run `python data/build_dataset.py --strict` and read the report.
3. Run `pytest tests/unit/test_dataset_integrity.py`.
4. Run `python manage.py seed` to load the changes.

To add a food for one user, no rebuild is needed: use **Create a custom food** in
the application. Custom foods are private, validated by the same rules, and live
alongside the library in search.
