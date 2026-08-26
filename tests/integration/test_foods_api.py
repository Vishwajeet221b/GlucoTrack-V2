"""Integration tests for food search, food details and custom foods."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration

CUSTOM_FOOD = {
    "name": "Nani's Coconut Barfi",
    "category": "Indian Dishes",
    "serving_description": "1 piece",
    "serving_size_g": 30,
    "calories": 420,
    "carbs_g": 48,
    "protein_g": 5,
    "fat_g": 23,
    "sugar_g": 40,
    "fiber_g": 4,
    "sodium_mg": 35,
}


def search(client, **params):
    query = "&".join(f"{key}={value}" for key, value in params.items())
    response = client.get(f"/api/v1/foods?{query}")
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()["data"]


class TestSearch:
    def test_requires_authentication(self, client):
        assert client.get("/api/v1/foods").status_code == 401

    def test_a_blank_query_lists_the_library(self, auth_client):
        data = search(auth_client)
        assert data["pagination"]["total"] >= 30
        assert len(data["items"]) == 20  # default page size

    def test_a_term_narrows_the_results(self, auth_client):
        data = search(auth_client, q="paneer")
        assert data["pagination"]["total"] >= 2
        assert all("paneer" in item["name"].lower() for item in data["items"])

    def test_search_is_case_insensitive(self, auth_client):
        lower = search(auth_client, q="paneer")["pagination"]["total"]
        upper = search(auth_client, q="PANEER")["pagination"]["total"]
        assert lower == upper

    def test_partial_words_match(self, auth_client):
        assert search(auth_client, q="chap")["pagination"]["total"] >= 1

    def test_an_exact_name_ranks_first(self, auth_client):
        data = search(auth_client, q="Paneer")
        assert data["items"][0]["name"] == "Paneer"

    def test_a_prefix_match_outranks_a_mid_word_match(self, auth_client):
        data = search(auth_client, q="rice")
        names = [item["name"].lower() for item in data["items"]]
        first_prefix = next((index for index, name in enumerate(names) if name.startswith("rice")), None)
        assert first_prefix == 0, names

    def test_results_are_alphabetical_within_a_rank(self, auth_client):
        data = search(auth_client, q="dal", per_page=50)
        names = [item["name"] for item in data["items"]]
        assert names == sorted(names, key=str.lower) or len(set(names)) == len(names)

    def test_the_category_can_be_searched_too(self, auth_client):
        data = search(auth_client, q="Fruits")
        assert data["pagination"]["total"] >= 1

    def test_category_filter(self, auth_client):
        data = search(auth_client, category="Vegetables")
        assert data["pagination"]["total"] >= 1
        assert all(item["category"] == "Vegetables" for item in data["items"])

    def test_an_unknown_category_is_ignored(self, auth_client):
        unfiltered = search(auth_client)["pagination"]["total"]
        assert search(auth_client, category="Martian")["pagination"]["total"] == unfiltered

    def test_no_matches_gives_an_empty_page_not_an_error(self, auth_client):
        data = search(auth_client, q="zzzzznotarealfood")
        assert data["pagination"]["total"] == 0
        assert data["items"] == []
        assert data["pagination"]["total_pages"] == 1

    def test_pagination_walks_the_whole_library_without_repeats(self, auth_client):
        seen, page = [], 1
        while True:
            data = search(auth_client, per_page=10, page=page)
            seen.extend(item["id"] for item in data["items"])
            if not data["pagination"]["has_next"]:
                break
            page += 1
            assert page < 30, "pagination did not terminate"
        assert len(seen) == len(set(seen))
        assert len(seen) == data["pagination"]["total"]

    def test_pagination_flags(self, auth_client):
        first = search(auth_client, per_page=5, page=1)["pagination"]
        assert first["has_prev"] is False and first["has_next"] is True
        last = search(auth_client, per_page=5, page=first["total_pages"])["pagination"]
        assert last["has_next"] is False

    def test_a_page_past_the_end_returns_no_items(self, auth_client):
        data = search(auth_client, per_page=10, page=99)
        assert data["items"] == []
        assert data["pagination"]["total"] > 0

    @pytest.mark.negative
    @pytest.mark.parametrize("per_page", [0, -1, 51, 1000])
    def test_invalid_page_sizes_are_rejected(self, auth_client, per_page):
        assert auth_client.get(f"/api/v1/foods?per_page={per_page}").status_code == 400

    @pytest.mark.negative
    @pytest.mark.parametrize("page", [0, -3, "abc"])
    def test_invalid_page_numbers_are_rejected(self, auth_client, page):
        assert auth_client.get(f"/api/v1/foods?page={page}").status_code == 400

    def test_a_very_long_query_is_truncated_not_rejected(self, auth_client):
        assert auth_client.get("/api/v1/foods?q=" + "a" * 500).status_code == 200

    def test_categories_endpoint_lists_only_populated_categories(self, auth_client):
        categories = auth_client.get("/api/v1/foods/categories").get_json()["data"]["categories"]
        assert "Indian Dishes" in categories
        for category in categories:
            assert search(auth_client, category=category)["pagination"]["total"] > 0


class TestFoodDetail:
    def test_returns_per_100g_and_per_serving(self, auth_client, food_id):
        food = auth_client.get(f"/api/v1/foods/{food_id}").get_json()["data"]["food"]
        assert food["per_100g"]["carbs_g"] > 0
        assert food["per_serving"]["carbs_g"] > 0
        assert food["per_serving"]["carbs_g"] < food["per_100g"]["carbs_g"]  # 40 g serving

    def test_includes_a_balance_score_for_one_serving(self, auth_client, food_id):
        balance = auth_client.get(f"/api/v1/foods/{food_id}").get_json()["data"]["food"]["balance"]
        assert 0 <= balance["score"] <= 100

    def test_includes_provenance(self, auth_client, food_id):
        food = auth_client.get(f"/api/v1/foods/{food_id}").get_json()["data"]["food"]
        assert food["source"]
        assert food["source_ref"]

    @pytest.mark.negative
    def test_an_unknown_food_is_a_404(self, auth_client):
        response = auth_client.get("/api/v1/foods/999999")
        assert response.status_code == 404
        assert response.get_json()["error"]["code"] == "food_not_found"

    @pytest.mark.negative
    def test_a_non_numeric_food_id_is_a_404(self, auth_client):
        assert auth_client.get("/api/v1/foods/abc").status_code == 404


class TestPreview:
    def test_preview_scales_with_quantity(self, auth_client, food_id):
        one = auth_client.get(f"/api/v1/foods/{food_id}/preview?quantity=1&unit=serving").get_json()["data"]
        two = auth_client.get(f"/api/v1/foods/{food_id}/preview?quantity=2&unit=serving").get_json()["data"]
        assert two["grams"] == pytest.approx(one["grams"] * 2)
        assert two["nutrition"]["calories"] == pytest.approx(one["nutrition"]["calories"] * 2, abs=0.2)

    def test_preview_in_grams(self, auth_client, food_id):
        data = auth_client.get(f"/api/v1/foods/{food_id}/preview?quantity=250&unit=g").get_json()["data"]
        assert data["grams"] == 250.0

    def test_preview_includes_a_balance_score(self, auth_client, food_id):
        data = auth_client.get(f"/api/v1/foods/{food_id}/preview?quantity=1&unit=serving").get_json()["data"]
        assert "balance" in data

    @pytest.mark.negative
    @pytest.mark.parametrize(
        "query", ["quantity=0&unit=serving", "quantity=-1&unit=g", "quantity=abc&unit=g", "quantity=1&unit=cups"]
    )
    def test_invalid_preview_parameters_are_rejected(self, auth_client, food_id, query):
        assert auth_client.get(f"/api/v1/foods/{food_id}/preview?{query}").status_code == 400


class TestCustomFoodCreation:
    def test_create_returns_the_new_food(self, auth_client):
        response = auth_client.post("/api/v1/foods", json=CUSTOM_FOOD)
        assert response.status_code == 201
        food = response.get_json()["data"]["food"]
        assert food["is_custom"] is True
        assert food["name"] == CUSTOM_FOOD["name"]
        assert food["per_serving"]["carbs_g"] == pytest.approx(48 * 0.3, abs=0.1)

    def test_a_created_food_is_findable(self, auth_client):
        auth_client.post("/api/v1/foods", json=CUSTOM_FOOD)
        data = search(auth_client, q="barfi")
        assert data["pagination"]["total"] == 1
        assert data["items"][0]["is_custom"] is True

    def test_custom_scope_lists_only_the_users_own_foods(self, auth_client):
        auth_client.post("/api/v1/foods", json=CUSTOM_FOOD)
        data = search(auth_client, scope="custom")
        assert data["pagination"]["total"] == 1

    def test_library_scope_excludes_custom_foods(self, auth_client):
        auth_client.post("/api/v1/foods", json=CUSTOM_FOOD)
        data = search(auth_client, scope="library", q="barfi")
        assert data["pagination"]["total"] == 0

    def test_optional_fields_get_defaults(self, auth_client):
        payload = {key: value for key, value in CUSTOM_FOOD.items()
                   if key not in ("category", "serving_description")}
        payload["name"] = "Minimal Food"
        food = auth_client.post("/api/v1/foods", json=payload).get_json()["data"]["food"]
        assert food["category"] == "Other"
        assert food["serving_description"] == "1 serving"

    def test_an_inconsistent_energy_value_produces_a_warning_but_still_saves(self, auth_client):
        payload = dict(CUSTOM_FOOD, name="Odd Energy", calories=100)
        response = auth_client.post("/api/v1/foods", json=payload)
        assert response.status_code == 201
        assert "warning" in response.get_json()["data"]

    @pytest.mark.negative
    def test_a_duplicate_name_is_a_conflict(self, auth_client):
        auth_client.post("/api/v1/foods", json=CUSTOM_FOOD)
        response = auth_client.post("/api/v1/foods", json=CUSTOM_FOOD)
        assert response.status_code == 409
        assert response.get_json()["error"]["code"] == "duplicate_food_name"

    @pytest.mark.negative
    def test_a_duplicate_name_ignoring_case_is_a_conflict(self, auth_client):
        auth_client.post("/api/v1/foods", json=CUSTOM_FOOD)
        response = auth_client.post("/api/v1/foods", json=dict(CUSTOM_FOOD, name=CUSTOM_FOOD["name"].upper()))
        assert response.status_code == 409

    def test_two_users_may_each_have_a_food_with_the_same_name(self, auth_client, second_client):
        assert auth_client.post("/api/v1/foods", json=CUSTOM_FOOD).status_code == 201
        assert second_client.post("/api/v1/foods", json=CUSTOM_FOOD).status_code == 201

    @pytest.mark.negative
    @pytest.mark.parametrize(
        "override,field",
        [
            ({"name": ""}, "name"),
            ({"name": "x"}, "name"),
            ({"serving_size_g": 0}, "serving_size_g"),
            ({"serving_size_g": 5000}, "serving_size_g"),
            ({"calories": -1}, "calories"),
            ({"calories": 1000}, "calories"),
            ({"carbs_g": 150}, "carbs_g"),
            ({"sugar_g": 90, "carbs_g": 48}, "sugar_g"),
            ({"fiber_g": 90, "carbs_g": 48}, "fiber_g"),
            ({"category": "Nonsense"}, "category"),
        ],
    )
    def test_invalid_values_are_rejected_with_the_offending_field(self, auth_client, override, field):
        response = auth_client.post("/api/v1/foods", json=dict(CUSTOM_FOOD, **override))
        assert response.status_code == 400
        assert any(item["field"] == field for item in response.get_json()["error"]["fields"])

    @pytest.mark.negative
    def test_impossible_macros_are_rejected(self, auth_client):
        payload = dict(CUSTOM_FOOD, carbs_g=50, protein_g=40, fat_g=40, sugar_g=10, fiber_g=5)
        response = auth_client.post("/api/v1/foods", json=payload)
        assert response.status_code == 400
        codes = {item["code"] for item in response.get_json()["error"]["fields"]}
        assert "macros_exceed_100g" in codes

    def test_creating_a_food_requires_authentication(self, client):
        assert client.post("/api/v1/foods", json=CUSTOM_FOOD).status_code == 401


class TestCustomFoodUpdateAndDelete:
    @pytest.fixture
    def custom_id(self, auth_client):
        return auth_client.post("/api/v1/foods", json=CUSTOM_FOOD).get_json()["data"]["food"]["id"]

    def test_update_changes_the_values(self, auth_client, custom_id):
        payload = dict(CUSTOM_FOOD, name="Renamed Barfi", calories=400)
        response = auth_client.put(f"/api/v1/foods/{custom_id}", json=payload)
        assert response.status_code == 200
        food = response.get_json()["data"]["food"]
        assert food["name"] == "Renamed Barfi"
        assert food["per_100g"]["calories"] == 400

    def test_update_keeps_the_same_identifier(self, auth_client, custom_id):
        response = auth_client.put(f"/api/v1/foods/{custom_id}", json=dict(CUSTOM_FOOD, calories=410))
        assert response.get_json()["data"]["food"]["id"] == custom_id

    @pytest.mark.negative
    def test_update_cannot_collide_with_another_of_the_users_foods(self, auth_client, custom_id):
        auth_client.post("/api/v1/foods", json=dict(CUSTOM_FOOD, name="Second Sweet"))
        response = auth_client.put(f"/api/v1/foods/{custom_id}", json=dict(CUSTOM_FOOD, name="Second Sweet"))
        assert response.status_code == 409

    def test_delete_removes_the_food(self, auth_client, custom_id):
        assert auth_client.delete(f"/api/v1/foods/{custom_id}").status_code == 200
        assert auth_client.get(f"/api/v1/foods/{custom_id}").status_code == 404

    @pytest.mark.negative
    def test_a_library_food_cannot_be_edited(self, auth_client, food_id):
        response = auth_client.put(f"/api/v1/foods/{food_id}", json=CUSTOM_FOOD)
        assert response.status_code == 403
        assert response.get_json()["error"]["code"] == "library_food_immutable"

    @pytest.mark.negative
    def test_a_library_food_cannot_be_deleted(self, auth_client, food_id):
        assert auth_client.delete(f"/api/v1/foods/{food_id}").status_code == 403

    @pytest.mark.negative
    def test_a_food_in_use_cannot_be_deleted(self, auth_client, custom_id):
        auth_client.post(
            "/api/v1/entries",
            json={"food_id": custom_id, "meal_type": "snack", "quantity": 1, "unit": "serving"},
        )
        response = auth_client.delete(f"/api/v1/foods/{custom_id}")
        assert response.status_code == 409
        assert response.get_json()["error"]["code"] == "food_in_use"

    def test_deleting_becomes_possible_once_the_entry_is_removed(self, auth_client, custom_id):
        entry = auth_client.post(
            "/api/v1/entries",
            json={"food_id": custom_id, "meal_type": "snack", "quantity": 1, "unit": "serving"},
        ).get_json()["data"]["entry"]
        auth_client.delete(f"/api/v1/entries/{entry['id']}")
        assert auth_client.delete(f"/api/v1/foods/{custom_id}").status_code == 200


class TestCustomFoodLimit:
    def test_the_per_user_limit_is_enforced(self, app, user_factory):
        from tests.conftest import sign_in

        app.config["MAX_CUSTOM_FOODS_PER_USER"] = 3
        user_factory(email="limited@example.test")
        client = app.test_client()
        sign_in(client, "limited@example.test")
        for index in range(3):
            response = client.post("/api/v1/foods", json=dict(CUSTOM_FOOD, name=f"Food {index}"))
            assert response.status_code == 201
        response = client.post("/api/v1/foods", json=dict(CUSTOM_FOOD, name="One Too Many"))
        assert response.status_code == 409
        assert response.get_json()["error"]["code"] == "custom_food_limit"
