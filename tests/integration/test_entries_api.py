"""Integration tests for logging, editing and deleting meal entries."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

pytestmark = pytest.mark.integration

TODAY = date.today().isoformat()
YESTERDAY = (date.today() - timedelta(days=1)).isoformat()
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


def entry_payload(food_id, **overrides):
    payload = {
        "food_id": food_id,
        "meal_type": "lunch",
        "quantity": 1,
        "unit": "serving",
        "log_date": TODAY,
    }
    payload.update(overrides)
    return payload


class TestCreate:
    def test_logging_a_food_returns_the_entry_with_its_nutrition(self, auth_client, food_id):
        response = auth_client.post("/api/v1/entries", json=entry_payload(food_id))
        assert response.status_code == 201
        entry = response.get_json()["data"]["entry"]
        assert entry["food_name"] == "Chapati / roti (whole wheat)"
        assert entry["grams"] == 40.0
        assert entry["nutrition"]["carbs_g"] > 0
        assert entry["quantity_label"] == "1 serving (1 chapati)"

    def test_quantity_scales_the_nutrition(self, auth_client, food_id):
        one = auth_client.post("/api/v1/entries", json=entry_payload(food_id, quantity=1))
        two = auth_client.post("/api/v1/entries", json=entry_payload(food_id, quantity=2))
        single = one.get_json()["data"]["entry"]["nutrition"]["carbs_g"]
        double = two.get_json()["data"]["entry"]["nutrition"]["carbs_g"]
        assert double == pytest.approx(single * 2, abs=0.2)

    def test_logging_in_grams(self, auth_client, food_id):
        entry = auth_client.post(
            "/api/v1/entries", json=entry_payload(food_id, quantity=75, unit="g")
        ).get_json()["data"]["entry"]
        assert entry["grams"] == 75.0
        assert entry["quantity_label"] == "75 g"

    @pytest.mark.equivalence
    @pytest.mark.parametrize("meal", ["breakfast", "lunch", "dinner", "snack"])
    def test_every_meal_type_can_be_logged(self, auth_client, food_id, meal):
        response = auth_client.post("/api/v1/entries", json=entry_payload(food_id, meal_type=meal))
        assert response.status_code == 201
        assert response.get_json()["data"]["entry"]["meal_type"] == meal

    def test_a_note_is_stored(self, auth_client, food_id):
        entry = auth_client.post(
            "/api/v1/entries", json=entry_payload(food_id, note="with extra ghee")
        ).get_json()["data"]["entry"]
        assert entry["note"] == "with extra ghee"

    def test_a_past_date_is_accepted(self, auth_client, food_id):
        entry = auth_client.post(
            "/api/v1/entries", json=entry_payload(food_id, log_date=YESTERDAY)
        ).get_json()["data"]["entry"]
        assert entry["log_date"] == YESTERDAY

    def test_a_missing_date_defaults_to_today(self, auth_client, food_id):
        payload = entry_payload(food_id)
        del payload["log_date"]
        entry = auth_client.post("/api/v1/entries", json=payload).get_json()["data"]["entry"]
        assert entry["log_date"] == TODAY

    def test_a_custom_food_can_be_logged(self, auth_client):
        food = auth_client.post(
            "/api/v1/foods",
            json={
                "name": "My Protein Shake", "serving_size_g": 300, "calories": 60,
                "carbs_g": 5, "protein_g": 8, "fat_g": 1, "sugar_g": 4, "fiber_g": 0, "sodium_mg": 80,
            },
        ).get_json()["data"]["food"]
        response = auth_client.post("/api/v1/entries", json=entry_payload(food["id"]))
        assert response.status_code == 201

    @pytest.mark.negative
    @pytest.mark.parametrize(
        "override,expected_status",
        [
            ({"quantity": 0}, 400),
            ({"quantity": -2}, 400),
            ({"quantity": "abc"}, 400),
            ({"quantity": 51, "unit": "serving"}, 400),
            ({"quantity": 5001, "unit": "g"}, 400),
            ({"unit": "cups"}, 400),
            ({"meal_type": "brunch"}, 400),
            ({"log_date": TOMORROW}, 400),
            ({"log_date": "not-a-date"}, 400),
            ({"food_id": 999999}, 404),
            ({"food_id": 0}, 400),
            ({"food_id": "abc"}, 400),
        ],
    )
    def test_invalid_entries_are_rejected(self, auth_client, food_id, override, expected_status):
        payload = entry_payload(food_id)
        payload.update(override)
        response = auth_client.post("/api/v1/entries", json=payload)
        assert response.status_code == expected_status, response.get_data(as_text=True)

    @pytest.mark.negative
    def test_the_error_names_the_offending_field(self, auth_client, food_id):
        response = auth_client.post("/api/v1/entries", json=entry_payload(food_id, quantity=0))
        fields = response.get_json()["error"]["fields"]
        assert any(item["field"] == "quantity" for item in fields)

    @pytest.mark.negative
    def test_logging_requires_authentication(self, client, food_id):
        assert client.post("/api/v1/entries", json=entry_payload(food_id)).status_code == 401

    @pytest.mark.negative
    def test_the_daily_entry_limit_is_enforced(self, app, food_id):
        from tests.conftest import _signed_in_client

        app.config["MAX_ENTRIES_PER_DAY"] = 3
        client = _signed_in_client(app, "limits@example.test")
        for _ in range(3):
            assert client.post("/api/v1/entries", json=entry_payload(food_id)).status_code == 201
        response = client.post("/api/v1/entries", json=entry_payload(food_id))
        assert response.status_code == 409
        assert response.get_json()["error"]["code"] == "daily_entry_limit"


class TestRead:
    def test_listing_a_day_groups_by_meal(self, auth_client, foods):
        auth_client.post("/api/v1/entries", json=entry_payload(foods["Idli, steamed"], meal_type="breakfast"))
        auth_client.post("/api/v1/entries", json=entry_payload(foods["Dal tadka (toor dal)"], meal_type="lunch"))
        data = auth_client.get(f"/api/v1/entries?date={TODAY}").get_json()["data"]
        assert data["count"] == 2
        assert len(data["by_meal"]["breakfast"]) == 1
        assert len(data["by_meal"]["lunch"]) == 1
        assert data["by_meal"]["dinner"] == []

    def test_listing_an_empty_day(self, auth_client):
        data = auth_client.get(f"/api/v1/entries?date={YESTERDAY}").get_json()["data"]
        assert data["count"] == 0
        assert all(rows == [] for rows in data["by_meal"].values())

    def test_a_single_entry_can_be_fetched(self, auth_client, logger, food_id):
        entry = logger(food_id)
        response = auth_client.get(f"/api/v1/entries/{entry['id']}")
        assert response.status_code == 200
        assert response.get_json()["data"]["entry"]["id"] == entry["id"]

    @pytest.mark.negative
    def test_an_unknown_entry_is_a_404(self, auth_client):
        response = auth_client.get("/api/v1/entries/424242")
        assert response.status_code == 404
        assert response.get_json()["error"]["code"] == "entry_not_found"

    @pytest.mark.negative
    def test_an_invalid_date_parameter_is_rejected(self, auth_client):
        response = auth_client.get("/api/v1/entries?date=19-08-2026")
        assert response.status_code == 400
        assert response.get_json()["error"]["code"] == "invalid_date"

    def test_entries_are_only_returned_for_the_requested_day(self, auth_client, logger, food_id):
        logger(food_id, day=date.today())
        logger(food_id, day=date.today() - timedelta(days=1))
        today_count = auth_client.get(f"/api/v1/entries?date={TODAY}").get_json()["data"]["count"]
        yesterday_count = auth_client.get(f"/api/v1/entries?date={YESTERDAY}").get_json()["data"]["count"]
        assert today_count == 1
        assert yesterday_count == 1


class TestUpdate:
    def test_quantity_can_be_changed_and_nutrition_follows(self, auth_client, logger, food_id):
        entry = logger(food_id, quantity=1)
        before = entry["nutrition"]["carbs_g"]
        response = auth_client.put(
            f"/api/v1/entries/{entry['id']}",
            json={"meal_type": "lunch", "quantity": 3, "unit": "serving", "log_date": TODAY},
        )
        assert response.status_code == 200
        after = response.get_json()["data"]["entry"]
        assert after["quantity"] == 3
        assert after["nutrition"]["carbs_g"] == pytest.approx(before * 3, abs=0.3)

    def test_the_meal_can_be_moved(self, auth_client, logger, food_id):
        entry = logger(food_id, meal="lunch")
        response = auth_client.put(
            f"/api/v1/entries/{entry['id']}",
            json={"meal_type": "dinner", "quantity": 1, "unit": "serving"},
        )
        assert response.get_json()["data"]["entry"]["meal_type"] == "dinner"

    def test_the_unit_can_be_switched(self, auth_client, logger, food_id):
        entry = logger(food_id, quantity=1, unit="serving")
        response = auth_client.put(
            f"/api/v1/entries/{entry['id']}",
            json={"meal_type": "lunch", "quantity": 100, "unit": "g"},
        )
        assert response.get_json()["data"]["entry"]["grams"] == 100.0

    def test_the_date_can_be_moved(self, auth_client, logger, food_id):
        entry = logger(food_id)
        response = auth_client.put(
            f"/api/v1/entries/{entry['id']}",
            json={"meal_type": "lunch", "quantity": 1, "unit": "serving", "log_date": YESTERDAY},
        )
        assert response.get_json()["data"]["entry"]["log_date"] == YESTERDAY

    def test_omitting_the_date_leaves_it_unchanged(self, auth_client, logger, food_id):
        entry = logger(food_id, day=date.today() - timedelta(days=2))
        response = auth_client.put(
            f"/api/v1/entries/{entry['id']}",
            json={"meal_type": "lunch", "quantity": 2, "unit": "serving"},
        )
        assert response.get_json()["data"]["entry"]["log_date"] == entry["log_date"]

    @pytest.mark.negative
    @pytest.mark.parametrize(
        "payload",
        [
            {"meal_type": "lunch", "quantity": 0, "unit": "serving"},
            {"meal_type": "lunch", "quantity": -1, "unit": "serving"},
            {"meal_type": "elevenses", "quantity": 1, "unit": "serving"},
            {"meal_type": "lunch", "quantity": 1, "unit": "litres"},
            {"meal_type": "lunch", "quantity": 1, "unit": "serving", "log_date": TOMORROW},
        ],
    )
    def test_invalid_updates_are_rejected(self, auth_client, logger, food_id, payload):
        entry = logger(food_id)
        assert auth_client.put(f"/api/v1/entries/{entry['id']}", json=payload).status_code == 400

    @pytest.mark.negative
    def test_a_rejected_update_does_not_change_the_entry(self, auth_client, logger, food_id):
        entry = logger(food_id, quantity=2)
        auth_client.put(
            f"/api/v1/entries/{entry['id']}",
            json={"meal_type": "lunch", "quantity": 0, "unit": "serving"},
        )
        unchanged = auth_client.get(f"/api/v1/entries/{entry['id']}").get_json()["data"]["entry"]
        assert unchanged["quantity"] == 2

    @pytest.mark.negative
    def test_updating_an_unknown_entry_is_a_404(self, auth_client):
        response = auth_client.put(
            "/api/v1/entries/424242", json={"meal_type": "lunch", "quantity": 1, "unit": "serving"}
        )
        assert response.status_code == 404


class TestDelete:
    def test_deleting_removes_the_entry(self, auth_client, logger, food_id):
        entry = logger(food_id)
        response = auth_client.delete(f"/api/v1/entries/{entry['id']}")
        assert response.status_code == 200
        assert response.get_json()["data"]["deleted"] is True
        assert auth_client.get(f"/api/v1/entries/{entry['id']}").status_code == 404

    def test_deleting_updates_the_daily_totals(self, auth_client, logger, food_id):
        entry = logger(food_id)
        before = auth_client.get(f"/api/v1/dashboard?date={TODAY}").get_json()["data"]["totals"]["carbs_g"]
        auth_client.delete(f"/api/v1/entries/{entry['id']}")
        after = auth_client.get(f"/api/v1/dashboard?date={TODAY}").get_json()["data"]["totals"]["carbs_g"]
        assert before > 0
        assert after == 0.0

    @pytest.mark.negative
    def test_deleting_twice_gives_a_404_the_second_time(self, auth_client, logger, food_id):
        entry = logger(food_id)
        assert auth_client.delete(f"/api/v1/entries/{entry['id']}").status_code == 200
        assert auth_client.delete(f"/api/v1/entries/{entry['id']}").status_code == 404

    def test_deleting_does_not_remove_the_food(self, auth_client, logger, food_id):
        entry = logger(food_id)
        auth_client.delete(f"/api/v1/entries/{entry['id']}")
        assert auth_client.get(f"/api/v1/foods/{food_id}").status_code == 200


class TestHtmlEntryEndpoints:
    def test_form_post_creates_an_entry_and_redirects(self, auth_client, food_id):
        response = auth_client.post(
            "/entries",
            data={"food_id": food_id, "meal_type": "dinner", "quantity": 1, "unit": "serving", "log_date": TODAY},
        )
        assert response.status_code == 302
        assert TODAY in response.headers["Location"]
        assert auth_client.get(f"/api/v1/entries?date={TODAY}").get_json()["data"]["count"] == 1

    def test_form_post_with_bad_data_flashes_an_error(self, auth_client, food_id):
        response = auth_client.post(
            "/entries",
            data={"food_id": food_id, "meal_type": "dinner", "quantity": 0, "unit": "serving", "log_date": TODAY},
            follow_redirects=True,
        )
        assert response.status_code == 200
        assert b"flash-error" in response.data

    def test_edit_page_renders_the_current_values(self, auth_client, logger, food_id):
        entry = logger(food_id, quantity=2)
        body = auth_client.get(f"/entries/{entry['id']}/edit").get_data(as_text=True)
        assert 'data-testid="edit-entry-form"' in body
        assert 'value="2.0"' in body or 'value="2"' in body

    def test_edit_form_saves_and_redirects(self, auth_client, logger, food_id):
        entry = logger(food_id, quantity=1)
        response = auth_client.post(
            f"/entries/{entry['id']}/edit",
            data={"meal_type": "snack", "quantity": 4, "unit": "serving", "log_date": TODAY},
        )
        assert response.status_code == 302
        updated = auth_client.get(f"/api/v1/entries/{entry['id']}").get_json()["data"]["entry"]
        assert updated["quantity"] == 4
        assert updated["meal_type"] == "snack"

    def test_edit_form_redisplays_errors(self, auth_client, logger, food_id):
        entry = logger(food_id)
        response = auth_client.post(
            f"/entries/{entry['id']}/edit",
            data={"meal_type": "lunch", "quantity": -5, "unit": "serving", "log_date": TODAY},
        )
        assert response.status_code == 400
        assert 'data-testid="error-quantity"' in response.get_data(as_text=True)

    def test_delete_form_removes_the_entry(self, auth_client, logger, food_id):
        entry = logger(food_id)
        response = auth_client.post(f"/entries/{entry['id']}/delete")
        assert response.status_code == 302
        assert auth_client.get(f"/api/v1/entries/{entry['id']}").status_code == 404
