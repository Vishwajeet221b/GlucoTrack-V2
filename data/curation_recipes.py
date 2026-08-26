"""Recipe-derived Indian prepared dishes.

IFCT 2017 and USDA SR28 are *ingredient* tables — neither contains cooked
composite dishes such as dal tadka or masala dosa, which is exactly what a meal
tracker needs.  Rather than invent numbers, each dish below is declared as a
standard household recipe: a list of ingredient references with raw edible
weights in grams, plus the weight of the finished dish (``yield_g``).

The build step sums the ingredient nutrients and divides by ``yield_g`` to get a
per-100 g composition.  Every derived row therefore traces back to measured IFCT
or USDA values, and the derivation is visible and reproducible.  ``yield_g``
encodes cooking water gain (rice, dal) or loss (dry sabzi, roti) and comes from
standard recipe yields.

Ingredient reference forms:
  ``("ifct", "<food code>", grams)``
  ``("usda", ["<long description tokens>"], grams)``
"""

from __future__ import annotations

SALT = ("usda", ["Salt, table"])
SUGAR = ("usda", ["Sugars, granulated"])
BUTTER = ("usda", ["Butter, salted"])
CURD = ("usda", ["Yogurt, plain, whole milk"])
CAULIFLOWER = ("usda", ["Cauliflower, raw"])
CARROT = ("usda", ["Carrots, raw"])
CUCUMBER = ("usda", ["Cucumber, with peel, raw"])

ATTA = ("ifct", "A019")
MAIDA = ("ifct", "A018")
RICE = ("ifct", "A015")
BROWN_RICE = ("ifct", "A013")
POHA = ("ifct", "A011")
SUJI = ("ifct", "A022")
JOWAR = ("ifct", "A005")
RAGI = ("ifct", "A010")
TOOR = ("ifct", "B021")
MOONG_DAL = ("ifct", "B010")
URAD_DAL = ("ifct", "B003")
URAD_WHOLE = ("ifct", "B004")
CHANA_DAL = ("ifct", "B001")
KALA_CHANA = ("ifct", "B002")
MASOOR = ("ifct", "B013")
RAJMA = ("ifct", "B020")
GHEE = ("ifct", "T013")
OIL = ("ifct", "T005")            # groundnut oil, the common Indian cooking oil
MILK_COW = ("ifct", "L002")
MILK_BUF = ("ifct", "L001")
PANEER = ("ifct", "L003")
EGG_BOILED = ("ifct", "M004")
ONION = ("ifct", "G017")
TOMATO = ("ifct", "D076")
POTATO = ("ifct", "F006")
PEAS = ("ifct", "D061")
BRINJAL = ("ifct", "D031")
BHINDI = ("ifct", "D056")
LAUKI = ("ifct", "D007")
PALAK = ("ifct", "C033")
CHICKEN_LEG = ("ifct", "N001")
MUTTON = ("ifct", "O001")
ROHU = ("ifct", "S006")
TAMARIND = ("ifct", "E064")
CUMIN = ("ifct", "G025")
CORIANDER_SEED = ("ifct", "G024")
TURMERIC = ("ifct", "G033")
CHILLI = ("ifct", "G022")
PEPPER = ("ifct", "G031")
GARLIC = ("ifct", "G011")
GINGER = ("ifct", "G014")
GREEN_CHILLI = ("ifct", "G008")
CURRY_LEAF = ("ifct", "G010")
GROUNDNUT = ("ifct", "H012")


def _ing(ref, grams):
    return (ref[0], ref[1], grams)


# fmt: off
RECIPES = [
    # ------------------------------------------------------------ Indian breads
    dict(name="Chapati / roti (whole wheat)", category="Indian Dishes",
         serving="1 chapati", serving_g=40, yield_g=40,
         ingredients=[_ing(ATTA, 30), _ing(OIL, 1), _ing(SALT, 0.25)]),
    dict(name="Paratha, plain", category="Indian Dishes",
         serving="1 paratha", serving_g=50, yield_g=50,
         ingredients=[_ing(ATTA, 35), _ing(GHEE, 5), _ing(SALT, 0.35)]),
    dict(name="Puri (deep fried)", category="Indian Dishes",
         serving="2 puris", serving_g=64, yield_g=32,
         ingredients=[_ing(ATTA, 25), _ing(OIL, 6), _ing(SALT, 0.25)]),
    dict(name="Jowar bhakri", category="Indian Dishes",
         serving="1 bhakri", serving_g=45, yield_g=45,
         ingredients=[_ing(JOWAR, 35), _ing(SALT, 0.25)]),
    dict(name="Ragi roti", category="Indian Dishes",
         serving="1 roti", serving_g=45, yield_g=45,
         ingredients=[_ing(RAGI, 35), _ing(SALT, 0.25)]),

    # -------------------------------------------------------------- Rice dishes
    dict(name="Rice, cooked, plain", category="Indian Dishes",
         serving="1 katori (150 g)", serving_g=150, yield_g=150,
         ingredients=[_ing(RICE, 50)]),
    dict(name="Brown rice, cooked", category="Indian Dishes",
         serving="1 katori (150 g)", serving_g=150, yield_g=150,
         ingredients=[_ing(BROWN_RICE, 50)]),
    dict(name="Jeera rice", category="Indian Dishes",
         serving="1 katori (155 g)", serving_g=155, yield_g=155,
         ingredients=[_ing(RICE, 50), _ing(GHEE, 5), _ing(CUMIN, 0.5), _ing(SALT, 0.5)]),
    dict(name="Vegetable pulao", category="Indian Dishes",
         serving="1 bowl (170 g)", serving_g=170, yield_g=170,
         ingredients=[_ing(RICE, 40), _ing(CARROT, 20), _ing(PEAS, 15), _ing(ONION, 10),
                      _ing(OIL, 6), _ing(SALT, 0.6), _ing(CUMIN, 0.3)]),
    dict(name="Chicken biryani", category="Indian Dishes",
         serving="1 plate (200 g)", serving_g=200, yield_g=200,
         ingredients=[_ing(RICE, 45), _ing(CHICKEN_LEG, 60), _ing(GHEE, 6), _ing(ONION, 20),
                      _ing(CURD, 15), _ing(SALT, 0.9), _ing(CUMIN, 0.5), _ing(CORIANDER_SEED, 0.5),
                      _ing(GINGER, 3), _ing(GARLIC, 3)]),
    dict(name="Khichdi (rice and moong dal)", category="Indian Dishes",
         serving="1 bowl (180 g)", serving_g=180, yield_g=180,
         ingredients=[_ing(RICE, 30), _ing(MOONG_DAL, 15), _ing(GHEE, 4), _ing(SALT, 0.6),
                      _ing(TURMERIC, 0.3)]),
    dict(name="Curd rice (dahi chawal)", category="Indian Dishes",
         serving="1 bowl (200 g)", serving_g=200, yield_g=200,
         ingredients=[_ing(RICE, 40), _ing(CURD, 80), _ing(SALT, 0.5), _ing(CURRY_LEAF, 1)]),

    # --------------------------------------------------------------- Dals, gravy
    dict(name="Dal tadka (toor dal)", category="Indian Dishes",
         serving="1 katori (200 g)", serving_g=200, yield_g=200,
         ingredients=[_ing(TOOR, 25), _ing(GHEE, 4), _ing(ONION, 15), _ing(TOMATO, 15),
                      _ing(SALT, 0.8), _ing(TURMERIC, 0.3), _ing(CUMIN, 0.3)]),
    dict(name="Dal fry (masoor dal)", category="Indian Dishes",
         serving="1 katori (200 g)", serving_g=200, yield_g=200,
         ingredients=[_ing(MASOOR, 25), _ing(OIL, 4), _ing(ONION, 15), _ing(TOMATO, 15),
                      _ing(SALT, 0.8), _ing(TURMERIC, 0.3)]),
    dict(name="Dal makhani", category="Indian Dishes",
         serving="1 katori (180 g)", serving_g=180, yield_g=180,
         ingredients=[_ing(URAD_WHOLE, 22), _ing(RAJMA, 6), _ing(BUTTER, 8), _ing(TOMATO, 20),
                      _ing(ONION, 12), _ing(MILK_BUF, 15), _ing(SALT, 0.8)]),
    dict(name="Rajma curry", category="Indian Dishes",
         serving="1 katori (180 g)", serving_g=180, yield_g=180,
         ingredients=[_ing(RAJMA, 30), _ing(OIL, 6), _ing(ONION, 20), _ing(TOMATO, 20),
                      _ing(SALT, 0.8), _ing(CORIANDER_SEED, 0.8), _ing(CHILLI, 0.3)]),
    dict(name="Chana masala (kala chana)", category="Indian Dishes",
         serving="1 katori (175 g)", serving_g=175, yield_g=175,
         ingredients=[_ing(KALA_CHANA, 30), _ing(OIL, 6), _ing(ONION, 20), _ing(TOMATO, 20),
                      _ing(SALT, 0.8), _ing(CORIANDER_SEED, 0.8)]),
    dict(name="Sambar", category="Indian Dishes",
         serving="1 katori (200 g)", serving_g=200, yield_g=200,
         ingredients=[_ing(TOOR, 15), _ing(LAUKI, 20), _ing(CARROT, 15), _ing(ONION, 10),
                      _ing(TAMARIND, 8), _ing(OIL, 3), _ing(SALT, 0.8), _ing(CURRY_LEAF, 1)]),
    dict(name="Rasam", category="Indian Dishes",
         serving="1 katori (200 g)", serving_g=200, yield_g=200,
         ingredients=[_ing(TOOR, 8), _ing(TOMATO, 20), _ing(TAMARIND, 10), _ing(GHEE, 2),
                      _ing(SALT, 0.8), _ing(PEPPER, 0.5), _ing(CUMIN, 0.5)]),

    # ------------------------------------------------------- South Indian tiffin
    dict(name="Idli, steamed", category="Indian Dishes",
         serving="2 idlis", serving_g=90, yield_g=45,
         ingredients=[_ing(RICE, 20), _ing(URAD_DAL, 7), _ing(SALT, 0.4)]),
    dict(name="Dosa, plain", category="Indian Dishes",
         serving="1 dosa", serving_g=60, yield_g=60,
         ingredients=[_ing(RICE, 30), _ing(URAD_DAL, 10), _ing(OIL, 3), _ing(SALT, 0.5)]),
    dict(name="Masala dosa", category="Indian Dishes",
         serving="1 dosa", serving_g=130, yield_g=130,
         ingredients=[_ing(RICE, 30), _ing(URAD_DAL, 10), _ing(OIL, 5), _ing(SALT, 0.6),
                      _ing(POTATO, 55), _ing(ONION, 12), _ing(TURMERIC, 0.2)]),
    dict(name="Uttapam, onion", category="Indian Dishes",
         serving="1 uttapam", serving_g=80, yield_g=80,
         ingredients=[_ing(RICE, 30), _ing(URAD_DAL, 10), _ing(OIL, 3), _ing(ONION, 15),
                      _ing(SALT, 0.5)]),
    dict(name="Medu vada", category="Indian Dishes",
         serving="2 vadas", serving_g=80, yield_g=40,
         ingredients=[_ing(URAD_DAL, 25), _ing(OIL, 8), _ing(SALT, 0.4)]),
    dict(name="Upma (semolina)", category="Indian Dishes",
         serving="1 bowl (110 g)", serving_g=110, yield_g=110,
         ingredients=[_ing(SUJI, 30), _ing(OIL, 5), _ing(ONION, 12), _ing(GREEN_CHILLI, 3),
                      _ing(SALT, 0.5), _ing(CURRY_LEAF, 1)]),
    dict(name="Poha, cooked", category="Indian Dishes",
         serving="1 bowl (115 g)", serving_g=115, yield_g=115,
         ingredients=[_ing(POHA, 30), _ing(OIL, 4), _ing(POTATO, 20), _ing(ONION, 15),
                      _ing(GROUNDNUT, 5), _ing(SALT, 0.5), _ing(TURMERIC, 0.2)]),

    # ------------------------------------------------------------------- Sabzis
    dict(name="Aloo sabzi (dry)", category="Indian Dishes",
         serving="1 katori (100 g)", serving_g=100, yield_g=100,
         ingredients=[_ing(POTATO, 100), _ing(OIL, 6), _ing(ONION, 12), _ing(SALT, 0.7),
                      _ing(TURMERIC, 0.3), _ing(CUMIN, 0.3)]),
    dict(name="Bhindi fry", category="Indian Dishes",
         serving="1 katori (90 g)", serving_g=90, yield_g=90,
         ingredients=[_ing(BHINDI, 100), _ing(OIL, 7), _ing(ONION, 10), _ing(SALT, 0.6)]),
    dict(name="Baingan bharta", category="Indian Dishes",
         serving="1 katori (150 g)", serving_g=150, yield_g=150,
         ingredients=[_ing(BRINJAL, 150), _ing(OIL, 8), _ing(ONION, 20), _ing(TOMATO, 20),
                      _ing(SALT, 0.8)]),
    dict(name="Mixed vegetable curry", category="Indian Dishes",
         serving="1 katori (175 g)", serving_g=175, yield_g=175,
         ingredients=[_ing(CAULIFLOWER, 40), _ing(CARROT, 30), _ing(PEAS, 20), _ing(POTATO, 30),
                      _ing(OIL, 7), _ing(ONION, 20), _ing(TOMATO, 20), _ing(SALT, 0.8)]),
    dict(name="Palak paneer", category="Indian Dishes",
         serving="1 katori (170 g)", serving_g=170, yield_g=170,
         ingredients=[_ing(PALAK, 120), _ing(PANEER, 40), _ing(OIL, 7), _ing(ONION, 15),
                      _ing(TOMATO, 15), _ing(SALT, 0.9)]),
    dict(name="Paneer butter masala", category="Indian Dishes",
         serving="1 katori (155 g)", serving_g=155, yield_g=155,
         ingredients=[_ing(PANEER, 50), _ing(BUTTER, 8), _ing(TOMATO, 45), _ing(ONION, 18),
                      _ing(MILK_BUF, 20), _ing(SALT, 0.9)]),

    # ------------------------------------------------------------- Non-vegetarian
    dict(name="Chicken curry", category="Indian Dishes",
         serving="1 katori (180 g)", serving_g=180, yield_g=180,
         ingredients=[_ing(CHICKEN_LEG, 100), _ing(OIL, 8), _ing(ONION, 25), _ing(TOMATO, 25),
                      _ing(SALT, 1.0), _ing(TURMERIC, 0.3), _ing(CORIANDER_SEED, 1),
                      _ing(GINGER, 3), _ing(GARLIC, 3)]),
    dict(name="Egg curry", category="Indian Dishes",
         serving="1 katori (175 g)", serving_g=175, yield_g=175,
         ingredients=[_ing(EGG_BOILED, 100), _ing(OIL, 7), _ing(ONION, 25), _ing(TOMATO, 25),
                      _ing(SALT, 0.9), _ing(TURMERIC, 0.3)]),
    dict(name="Fish curry (rohu)", category="Indian Dishes",
         serving="1 katori (175 g)", serving_g=175, yield_g=175,
         ingredients=[_ing(ROHU, 100), _ing(OIL, 7), _ing(ONION, 20), _ing(TOMATO, 20),
                      _ing(TAMARIND, 6), _ing(SALT, 0.9)]),
    dict(name="Mutton curry", category="Indian Dishes",
         serving="1 katori (180 g)", serving_g=180, yield_g=180,
         ingredients=[_ing(MUTTON, 100), _ing(OIL, 9), _ing(ONION, 25), _ing(TOMATO, 25),
                      _ing(SALT, 1.0), _ing(CORIANDER_SEED, 1)]),

    # ------------------------------------------------------- Sides, drinks, sweets
    dict(name="Cucumber raita", category="Indian Dishes",
         serving="1 katori (118 g)", serving_g=118, yield_g=118,
         ingredients=[_ing(CURD, 80), _ing(CUCUMBER, 40), _ing(SALT, 0.4), _ing(CUMIN, 0.3)]),
    dict(name="Lassi, sweet", category="Beverages",
         serving="1 glass (200 ml)", serving_g=200, yield_g=172,
         ingredients=[_ing(CURD, 100), _ing(SUGAR, 12)]),
    dict(name="Chai (tea with milk and sugar)", category="Beverages",
         serving="1 cup (180 ml)", serving_g=180, yield_g=180,
         ingredients=[_ing(MILK_COW, 60), _ing(SUGAR, 6)]),
    dict(name="Kheer (rice pudding)", category="Indian Dishes",
         serving="1 katori (150 g)", serving_g=150, yield_g=150,
         ingredients=[_ing(MILK_COW, 150), _ing(RICE, 12), _ing(SUGAR, 15)]),
    dict(name="Suji halwa", category="Indian Dishes",
         serving="1 katori (90 g)", serving_g=90, yield_g=90,
         ingredients=[_ing(SUJI, 25), _ing(GHEE, 10), _ing(SUGAR, 20)]),
    dict(name="Samosa", category="Indian Dishes",
         serving="1 samosa", serving_g=60, yield_g=60,
         ingredients=[_ing(MAIDA, 25), _ing(OIL, 8), _ing(POTATO, 30), _ing(PEAS, 5),
                      _ing(SALT, 0.5), _ing(CUMIN, 0.2)]),
    dict(name="Onion pakora (besan)", category="Indian Dishes",
         serving="4 pieces (55 g)", serving_g=55, yield_g=55,
         ingredients=[_ing(CHANA_DAL, 25), _ing(OIL, 8), _ing(ONION, 30), _ing(SALT, 0.5),
                      _ing(CHILLI, 0.3)]),
]
# fmt: on
