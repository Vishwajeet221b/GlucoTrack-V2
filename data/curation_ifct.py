"""Curated selection of Indian foods from the Indian Food Composition Tables 2017.

Entries reference IFCT food codes directly (``A015``, ``B021``, ...), so the
build is exact and reproducible rather than dependent on fuzzy name matching.

IFCT reports **available carbohydrate** separately from dietary fibre, whereas
USDA (and food labels) report **total carbohydrate including fibre**.  The build
step normalises IFCT rows to the label convention by adding fibre back, so every
row in the shipped database uses one consistent definition.  See
``docs/DATASET.md``.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Documented source errata
# ---------------------------------------------------------------------------
# The build step cross-checks every published energy value against the
# macronutrients reported for the same food (Atwater 4/4/9).  One IFCT row fails
# that check by a wide margin and is corrected here rather than silently shipped
# or silently dropped.  Each correction records why.
IFCT_ENERGY_KJ_CORRECTIONS = {
    # N001 reports 1605 kJ (383 kcal) for raw skinless chicken leg while listing
    # 67.6 g water, 19.4 g protein and 12.6 g fat.  The three neighbouring cuts
    # with near-identical macros report 807-836 kJ, and 4/4/9 on the reported
    # macros gives 801 kJ, so 1605 is inconsistent with the row's own data.
    # Replaced with the Atwater value derived from that row's macronutrients.
    "N001": (
        801.0,
        "energy corrected from 1605 kJ (inconsistent with reported macronutrients) "
        "to 801 kJ derived by Atwater 4/4/9 from this row's own protein and fat",
    ),
}

# Foods whose energy legitimately cannot be reproduced from carbohydrate,
# protein and fat, so the Atwater cross-check is not applied to them.
ENERGY_CHECK_EXEMPT_NAMES = {
    "Beer, regular",  # ethanol contributes ~7 kcal/g and is not a tracked macro
}

# fmt: off
IFCT_SELECTION = [
    # ------------------------------------------------- Cereals, millets, flours
    dict(code="A015", name="Rice, white, raw (milled)", category="Grains & Cereals", serving="1 cup uncooked", serving_g=185),
    dict(code="A013", name="Rice, brown, raw", category="Grains & Cereals", serving="1 cup uncooked", serving_g=185),
    dict(code="A014", name="Rice, parboiled, raw", category="Grains & Cereals", serving="1 cup uncooked", serving_g=185),
    dict(code="A011", name="Poha (rice flakes), dry", category="Grains & Cereals", serving="1 cup", serving_g=50),
    dict(code="A012", name="Murmura (puffed rice)", category="Grains & Cereals", serving="1 cup", serving_g=15),
    dict(code="A019", name="Atta (whole wheat flour)", category="Grains & Cereals", serving="1 cup", serving_g=120),
    dict(code="A018", name="Maida (refined wheat flour)", category="Grains & Cereals", serving="1 cup", serving_g=125),
    dict(code="A022", name="Suji / rava (semolina), dry", category="Grains & Cereals", serving="1/2 cup", serving_g=90),
    dict(code="A023", name="Vermicelli (seviyan), dry", category="Grains & Cereals", serving="1 cup", serving_g=80),
    dict(code="A003", name="Bajra (pearl millet)", category="Grains & Cereals", serving="1/2 cup", serving_g=90),
    dict(code="A005", name="Jowar (sorghum)", category="Grains & Cereals", serving="1/2 cup", serving_g=90),
    dict(code="A010", name="Ragi (finger millet)", category="Grains & Cereals", serving="1/2 cup", serving_g=90),
    dict(code="A006", name="Maize (corn), dry", category="Grains & Cereals", serving="1/2 cup", serving_g=90),
    dict(code="A004", name="Barley (jau)", category="Grains & Cereals", serving="1/2 cup", serving_g=90),

    # --------------------------------------------------------- Dals and pulses
    dict(code="B021", name="Toor dal (red gram, split), dry", category="Legumes & Pulses", serving="1/2 cup", serving_g=100),
    dict(code="B010", name="Moong dal (green gram, split), dry", category="Legumes & Pulses", serving="1/2 cup", serving_g=100),
    dict(code="B011", name="Moong whole (green gram), dry", category="Legumes & Pulses", serving="1/2 cup", serving_g=100),
    dict(code="B003", name="Urad dal (black gram, split), dry", category="Legumes & Pulses", serving="1/2 cup", serving_g=100),
    dict(code="B004", name="Urad whole (black gram), dry", category="Legumes & Pulses", serving="1/2 cup", serving_g=100),
    dict(code="B001", name="Chana dal (Bengal gram, split), dry", category="Legumes & Pulses", serving="1/2 cup", serving_g=100),
    dict(code="B002", name="Kala chana (Bengal gram, whole), dry", category="Legumes & Pulses", serving="1/2 cup", serving_g=100),
    dict(code="B013", name="Masoor dal (lentil, split), dry", category="Legumes & Pulses", serving="1/2 cup", serving_g=100),
    dict(code="B020", name="Rajma (red kidney beans), dry", category="Legumes & Pulses", serving="1/2 cup", serving_g=100),
    dict(code="B017", name="Dry peas (matar)", category="Legumes & Pulses", serving="1/2 cup", serving_g=100),
    dict(code="B012", name="Horse gram (kulthi), dry", category="Legumes & Pulses", serving="1/2 cup", serving_g=100),
    dict(code="B025", name="Soybean, white, dry", category="Legumes & Pulses", serving="1/2 cup", serving_g=100),
    dict(code="B005", name="Lobia / cowpea (brown), dry", category="Legumes & Pulses", serving="1/2 cup", serving_g=100),

    # ------------------------------------------------------------------- Dairy
    dict(code="L002", name="Milk, cow, whole", category="Dairy & Eggs", serving="1 glass (200 ml)", serving_g=205),
    dict(code="L001", name="Milk, buffalo, whole", category="Dairy & Eggs", serving="1 glass (200 ml)", serving_g=205),
    dict(code="L003", name="Paneer", category="Dairy & Eggs", serving="1 piece (50 g)", serving_g=50),
    dict(code="L004", name="Khoa (milk solids)", category="Dairy & Eggs", serving="2 tablespoons", serving_g=30),

    # -------------------------------------------------------------------- Eggs
    dict(code="M004", name="Egg, hen, whole, boiled", category="Dairy & Eggs", serving="1 egg", serving_g=50),
    dict(code="M001", name="Egg, hen, whole, raw", category="Dairy & Eggs", serving="1 egg", serving_g=50),
    dict(code="M007", name="Egg omelette", category="Dairy & Eggs", serving="1 omelette", serving_g=60),

    # ---------------------------------------------------------- Oils and fats
    dict(code="T013", name="Ghee", category="Oils & Fats", serving="1 teaspoon", serving_g=5),
    dict(code="T006", name="Mustard oil", category="Oils & Fats", serving="1 teaspoon", serving_g=5),
    dict(code="T005", name="Groundnut oil", category="Oils & Fats", serving="1 teaspoon", serving_g=5),
    dict(code="T014", name="Vanaspati", category="Oils & Fats", serving="1 teaspoon", serving_g=5),

    # ------------------------------------------------------------------ Sugars
    dict(code="I001", name="Jaggery (gur), cane", category="Snacks & Sweets", serving="1 tablespoon", serving_g=15),

    # ---------------------------------------------------------- Nuts and seeds
    dict(code="H012", name="Groundnut (peanut), raw", category="Nuts & Seeds", serving="1 oz (28 g)", serving_g=28),
    dict(code="H007", name="Coconut, fresh kernel", category="Nuts & Seeds", serving="1/4 cup grated", serving_g=20),
    dict(code="H006", name="Coconut, dry (copra)", category="Nuts & Seeds", serving="2 tablespoons", serving_g=20),
    dict(code="H011", name="Sesame seeds (til), white", category="Nuts & Seeds", serving="1 tablespoon", serving_g=10),
    dict(code="H020", name="Sunflower seeds (IFCT)", category="Nuts & Seeds", serving="1 tablespoon", serving_g=10),

    # -------------------------------------------------------- Roots and tubers
    dict(code="F006", name="Potato, raw (brown skin)", category="Vegetables", serving="1 medium", serving_g=100),
    dict(code="F013", name="Sweet potato, raw", category="Vegetables", serving="1 medium", serving_g=130),
    dict(code="F017", name="Elephant yam (suran)", category="Vegetables", serving="1 cup cubes", serving_g=120),
    dict(code="F015", name="Tapioca (cassava)", category="Vegetables", serving="1 cup", serving_g=120),
    dict(code="F004", name="Colocasia (arbi)", category="Vegetables", serving="1 cup", serving_g=120),

    # ----------------------------------------------------- Vegetables (Indian)
    dict(code="D031", name="Brinjal (baingan / eggplant)", category="Vegetables", serving="1 cup cubes", serving_g=82),
    dict(code="D056", name="Bhindi (okra / ladies finger)", category="Vegetables", serving="1 cup sliced", serving_g=100),
    dict(code="D007", name="Bottle gourd (lauki)", category="Vegetables", serving="1 cup cubes", serving_g=116),
    dict(code="D004", name="Bitter gourd (karela)", category="Vegetables", serving="1 cup sliced", serving_g=93),
    dict(code="D068", name="Ridge gourd (turai)", category="Vegetables", serving="1 cup", serving_g=100),
    dict(code="D070", name="Snake gourd (padwal)", category="Vegetables", serving="1 cup", serving_g=100),
    dict(code="D061", name="Green peas, fresh", category="Vegetables", serving="1/2 cup", serving_g=72),
    dict(code="D039", name="Cluster beans (gavar)", category="Vegetables", serving="1 cup", serving_g=100),
    dict(code="D046", name="Drumstick (moringa pod)", category="Vegetables", serving="1 cup", serving_g=100),
    dict(code="D049", name="French beans", category="Vegetables", serving="1 cup", serving_g=100),
    dict(code="D001", name="Ash gourd (petha)", category="Vegetables", serving="1 cup", serving_g=100),
    dict(code="D051", name="Jackfruit, raw (kathal)", category="Vegetables", serving="1 cup", serving_g=100),
    dict(code="D063", name="Raw banana (green plantain)", category="Vegetables", serving="1 medium", serving_g=120),

    # ---------------------------------------------------- Green leafy (Indian)
    dict(code="C033", name="Palak (spinach), raw", category="Vegetables", serving="1 cup chopped", serving_g=60),
    dict(code="C020", name="Methi (fenugreek leaves), raw", category="Vegetables", serving="1 cup chopped", serving_g=50),
    dict(code="C002", name="Amaranth leaves (chaulai), raw", category="Vegetables", serving="1 cup chopped", serving_g=50),
    dict(code="C019", name="Drumstick leaves (moringa), raw", category="Vegetables", serving="1 cup", serving_g=40),
    dict(code="C026", name="Mustard leaves (sarson), raw", category="Vegetables", serving="1 cup chopped", serving_g=56),
    dict(code="C018", name="Colocasia leaves (arbi patta), raw", category="Vegetables", serving="1 cup", serving_g=40),

    # --------------------------------------------------------- Fruits (Indian)
    dict(code="E036", name="Mango, ripe (Banganapalli)", category="Fruits", serving="1 cup pieces", serving_g=165),
    dict(code="E060", name="Sapota (chikoo)", category="Fruits", serving="1 fruit", serving_g=90),
    dict(code="E030", name="Jackfruit, ripe", category="Fruits", serving="1 cup pieces", serving_g=150),
    dict(code="E064", name="Tamarind pulp", category="Condiments & Spices", serving="1 tablespoon", serving_g=15),
    dict(code="E021", name="Amla (Indian gooseberry)", category="Fruits", serving="1 fruit", serving_g=50),
    dict(code="E016", name="Custard apple (sitaphal)", category="Fruits", serving="1 fruit", serving_g=150),
    dict(code="E035", name="Litchi", category="Fruits", serving="5 fruits", serving_g=95),
    dict(code="E045", name="Musk melon (kharbooja)", category="Fruits", serving="1 cup cubes", serving_g=160),
    dict(code="E034", name="Sweet lime (mosambi), pulp", category="Fruits", serving="1 fruit", serving_g=150),
    dict(code="E020", name="Fig, fresh (anjeer)", category="Fruits", serving="2 figs", serving_g=100),
    dict(code="E057", name="Raisins, dried, black (kishmish)", category="Fruits", serving="1/4 cup", serving_g=40),

    # ------------------------------------------------- Poultry, meat, seafood
    dict(code="N003", name="Chicken breast, skinless, raw", category="Meat & Poultry", serving="1 breast (150 g)", serving_g=150),
    dict(code="N001", name="Chicken leg, skinless, raw", category="Meat & Poultry", serving="1 leg (120 g)", serving_g=120),
    dict(code="O001", name="Mutton (goat), shoulder, raw", category="Meat & Poultry", serving="100 g", serving_g=100),
    dict(code="S006", name="Rohu fish, raw", category="Fish & Seafood", serving="1 piece (100 g)", serving_g=100),
    dict(code="S002", name="Catla fish, raw", category="Fish & Seafood", serving="1 piece (100 g)", serving_g=100),
    dict(code="S008", name="Prawns, big, raw", category="Fish & Seafood", serving="100 g", serving_g=100),

    # ---------------------------------------------------- Condiments & spices
    dict(code="G025", name="Cumin seeds (jeera)", category="Condiments & Spices", serving="1 teaspoon", serving_g=2),
    dict(code="G024", name="Coriander seeds (dhania)", category="Condiments & Spices", serving="1 teaspoon", serving_g=2),
    dict(code="G033", name="Turmeric powder (haldi)", category="Condiments & Spices", serving="1 teaspoon", serving_g=2),
    dict(code="G022", name="Red chilli, dried", category="Condiments & Spices", serving="1 teaspoon powder", serving_g=2),
    dict(code="G031", name="Black pepper (kali mirch)", category="Condiments & Spices", serving="1/2 teaspoon", serving_g=1),
    dict(code="G011", name="Garlic (lehsun)", category="Condiments & Spices", serving="2 cloves", serving_g=6),
    dict(code="G014", name="Ginger, fresh (adrak)", category="Condiments & Spices", serving="1 teaspoon grated", serving_g=5),
    dict(code="G009", name="Coriander leaves (dhania patta)", category="Condiments & Spices", serving="2 tablespoons", serving_g=10),
    dict(code="G016", name="Mint leaves (pudina)", category="Condiments & Spices", serving="2 tablespoons", serving_g=10),
    dict(code="G010", name="Curry leaves (kadi patta)", category="Condiments & Spices", serving="1 sprig", serving_g=2),
    dict(code="G026", name="Fenugreek seeds (methi dana)", category="Condiments & Spices", serving="1 teaspoon", serving_g=2),
    dict(code="G008", name="Green chilli", category="Condiments & Spices", serving="1 chilli", serving_g=5),
    dict(code="G020", name="Cardamom, green (elaichi)", category="Condiments & Spices", serving="2 pods", serving_g=1),
    dict(code="G023", name="Cloves (laung)", category="Condiments & Spices", serving="2 cloves", serving_g=1),
    dict(code="G019", name="Asafoetida (hing)", category="Condiments & Spices", serving="1 pinch", serving_g=0.5),

    # ------------------------------------------------------------------- Misc
    dict(code="K002", name="Coconut water", category="Beverages", serving="1 cup (240 ml)", serving_g=240),
]
# fmt: on
