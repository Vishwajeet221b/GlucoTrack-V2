"""Authorisation tests: a user must reach only their own data.

Every write and read path that takes an identifier is probed with a second
user's session (insecure direct object reference), and with no session at all.
"""

from __future__ import annotations

from datetime import date

import pytest

pytestmark = [pytest.mark.security, pytest.mark.regression]

TODAY = date.today().isoformat()

CUSTOM_FOOD = {
    "name": "Private Recipe", "serving_size_g": 100, "calories": 200,
    "carbs_g": 20, "protein_g": 10, "fat_g": 8, "sugar_g": 5, "fiber_g": 3, "sodium_mg": 100,
}


@pytest.fixture
def owned(auth_client, food_id):
    """An entry and a custom food belonging to the primary user."""
    entry = auth_client.post(
        "/api/v1/entries",
        json={"food_id": food_id, "meal_type": "lunch", "quantity": 2,
              "unit": "serving", "log_date": TODAY, "note": "private note"},
    ).get_json()["data"]["entry"]
    food = auth_client.post("/api/v1/foods", json=CUSTOM_FOOD).get_json()["data"]["food"]
    return {"entry_id": entry["id"], "food_id": food["id"]}


class TestMealEntryOwnership:
    def test_another_user_cannot_read_an_entry(self, second_client, owned):
        response = second_client.get(f"/api/v1/entries/{owned['entry_id']}")
        assert response.status_code == 404
        assert response.get_json()["error"]["code"] == "entry_not_found"

    def test_another_user_cannot_update_an_entry(self, second_client, owned):
        response = second_client.put(
            f"/api/v1/entries/{owned['entry_id']}",
            json={"meal_type": "dinner", "quantity": 99, "unit": "serving"},
        )
        assert response.status_code == 404

    def test_another_user_cannot_delete_an_entry(self, second_client, owned):
        assert second_client.delete(f"/api/v1/entries/{owned['entry_id']}").status_code == 404

    def test_a_failed_attempt_leaves_the_entry_untouched(self, auth_client, second_client, owned):
        second_client.put(
            f"/api/v1/entries/{owned['entry_id']}",
            json={"meal_type": "dinner", "quantity": 99, "unit": "serving"},
        )
        second_client.delete(f"/api/v1/entries/{owned['entry_id']}")
        entry = auth_client.get(f"/api/v1/entries/{owned['entry_id']}").get_json()["data"]["entry"]
        assert entry["quantity"] == 2
        assert entry["meal_type"] == "lunch"

    def test_another_user_cannot_reach_the_html_edit_page(self, second_client, owned):
        assert second_client.get(f"/entries/{owned['entry_id']}/edit").status_code == 404

    def test_another_user_cannot_post_the_html_delete(self, second_client, owned):
        assert second_client.post(f"/entries/{owned['entry_id']}/delete").status_code == 404

    def test_the_response_does_not_leak_that_the_id_exists(self, second_client, owned):
        """A 403 would confirm the id; a 404 is indistinguishable from absent."""
        existing = second_client.get(f"/api/v1/entries/{owned['entry_id']}")
        absent = second_client.get("/api/v1/entries/98765432")
        assert existing.status_code == absent.status_code == 404
        assert existing.get_json() == absent.get_json()

    def test_a_signed_out_visitor_cannot_read_an_entry(self, client, owned):
        assert client.get(f"/api/v1/entries/{owned['entry_id']}").status_code == 401

    def test_a_signed_out_visitor_cannot_delete_an_entry(self, client, owned):
        assert client.delete(f"/api/v1/entries/{owned['entry_id']}").status_code == 401


class TestCustomFoodOwnership:
    def test_another_user_cannot_read_the_custom_food(self, second_client, owned):
        assert second_client.get(f"/api/v1/foods/{owned['food_id']}").status_code == 404

    def test_another_user_cannot_update_the_custom_food(self, second_client, owned):
        response = second_client.put(f"/api/v1/foods/{owned['food_id']}", json=CUSTOM_FOOD)
        assert response.status_code == 404

    def test_another_user_cannot_delete_the_custom_food(self, second_client, owned):
        assert second_client.delete(f"/api/v1/foods/{owned['food_id']}").status_code == 404

    def test_another_user_cannot_see_it_in_search_results(self, second_client, owned):
        data = second_client.get("/api/v1/foods?q=Private Recipe").get_json()["data"]
        assert data["pagination"]["total"] == 0

    def test_another_user_cannot_see_it_by_listing_everything(self, second_client, owned):
        data = second_client.get("/api/v1/foods?per_page=50").get_json()["data"]
        assert all(item["id"] != owned["food_id"] for item in data["items"])

    def test_another_user_cannot_log_it(self, second_client, owned):
        response = second_client.post(
            "/api/v1/entries",
            json={"food_id": owned["food_id"], "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY},
        )
        assert response.status_code == 404

    def test_another_user_cannot_reach_the_html_pages(self, second_client, owned):
        assert second_client.get(f"/foods/{owned['food_id']}").status_code == 404
        assert second_client.get(f"/foods/{owned['food_id']}/edit").status_code == 404
        assert second_client.post(f"/foods/{owned['food_id']}/delete").status_code == 404

    def test_the_owner_still_has_full_access(self, auth_client, owned):
        assert auth_client.get(f"/api/v1/foods/{owned['food_id']}").status_code == 200
        assert auth_client.get(f"/foods/{owned['food_id']}").status_code == 200
        assert auth_client.get(f"/foods/{owned['food_id']}/edit").status_code == 200


class TestSharedLibraryIsReadOnly:
    def test_nobody_can_edit_a_library_food(self, auth_client, second_client, food_id):
        for client in (auth_client, second_client):
            response = client.put(f"/api/v1/foods/{food_id}", json=CUSTOM_FOOD)
            assert response.status_code == 403
            assert response.get_json()["error"]["code"] == "library_food_immutable"

    def test_nobody_can_delete_a_library_food(self, auth_client, second_client, food_id):
        for client in (auth_client, second_client):
            assert client.delete(f"/api/v1/foods/{food_id}").status_code == 403

    def test_everyone_can_read_a_library_food(self, auth_client, second_client, food_id):
        for client in (auth_client, second_client):
            assert client.get(f"/api/v1/foods/{food_id}").status_code == 200


class TestProfileAndGoalIsolation:
    def test_goals_are_per_user(self, auth_client, second_client):
        auth_client.put(
            "/api/v1/goals",
            json={"calories": 1600, "carbs_g": 160, "protein_g": 90, "fat_g": 55,
                  "sugar_g": 40, "fiber_g": 22, "sodium_mg": 1700},
        )
        assert second_client.get("/api/v1/goals").get_json()["data"]["goals"]["carbs_g"] == 200

    def test_profiles_are_per_user(self, auth_client, second_client):
        auth_client.put(
            "/api/v1/profile",
            json={"age": 55, "sex": "male", "height_cm": 190, "weight_kg": 95,
                  "activity_level": "sedentary", "goal_type": "lose"},
        )
        assert second_client.get("/api/v1/profile").get_json()["data"]["profile"]["age"] == 30

    def test_a_signed_out_visitor_cannot_read_a_profile(self, client):
        assert client.get("/api/v1/profile").status_code == 401

    def test_a_signed_out_visitor_cannot_change_goals(self, client):
        assert client.put("/api/v1/goals", json={"calories": 2000}).status_code == 401


class TestEveryProtectedEndpoint:
    """A sweep: no protected route may answer without a session."""

    PROTECTED = [
        ("GET", "/api/v1/auth/me"),
        ("POST", "/api/v1/auth/logout"),
        ("GET", "/api/v1/profile"),
        ("PUT", "/api/v1/profile"),
        ("GET", "/api/v1/goals"),
        ("PUT", "/api/v1/goals"),
        ("GET", "/api/v1/goals/suggest"),
        ("POST", "/api/v1/goals/apply-suggestion"),
        ("GET", "/api/v1/foods"),
        ("GET", "/api/v1/foods/categories"),
        ("GET", "/api/v1/foods/1"),
        ("GET", "/api/v1/foods/1/preview"),
        ("POST", "/api/v1/foods"),
        ("PUT", "/api/v1/foods/1"),
        ("DELETE", "/api/v1/foods/1"),
        ("GET", "/api/v1/entries"),
        ("POST", "/api/v1/entries"),
        ("GET", "/api/v1/entries/1"),
        ("PUT", "/api/v1/entries/1"),
        ("DELETE", "/api/v1/entries/1"),
        ("GET", "/api/v1/dashboard"),
        ("GET", "/api/v1/history"),
        ("GET", "/api/v1/score"),
    ]

    @pytest.mark.parametrize("method,path", PROTECTED)
    def test_api_route_requires_authentication(self, client, method, path):
        response = client.open(path, method=method, json={})
        assert response.status_code == 401, f"{method} {path} returned {response.status_code}"
        assert response.get_json()["error"]["code"] == "authentication_required"

    PUBLIC = [
        ("GET", "/api/v1/health"),
        ("GET", "/api/v1/meta"),
        ("POST", "/api/v1/auth/register"),
        ("POST", "/api/v1/auth/login"),
    ]

    @pytest.mark.parametrize("method,path", PUBLIC)
    def test_public_route_does_not_require_authentication(self, client, method, path):
        response = client.open(path, method=method, json={})
        assert response.status_code != 401


class TestSessionHandling:
    def test_signing_out_revokes_access_immediately(self, auth_client, food_id):
        auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "lunch", "quantity": 1,
                  "unit": "serving", "log_date": TODAY},
        )
        auth_client.post("/api/v1/auth/logout")
        assert auth_client.get("/api/v1/dashboard").status_code == 401
        assert auth_client.get("/api/v1/entries").status_code == 401

    def test_a_forged_session_cookie_is_rejected(self, app, auth_client):
        client = app.test_client()
        client.set_cookie("glucotrack_session", "this-is-not-a-signed-session", domain="localhost")
        assert client.get("/api/v1/auth/me").status_code == 401

    def test_a_tampered_session_cookie_is_rejected(self, app, auth_client):
        original = None
        for cookie in getattr(auth_client, "_cookies", {}).values():
            if cookie.key == "glucotrack_session":
                original = cookie.value
        assert original, "no session cookie was set"
        tampered = original[:-4] + ("aaaa" if not original.endswith("aaaa") else "bbbb")
        client = app.test_client()
        client.set_cookie("glucotrack_session", tampered, domain="localhost")
        assert client.get("/api/v1/auth/me").status_code == 401
