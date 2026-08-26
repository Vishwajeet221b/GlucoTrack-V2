"""Functional tests for page rendering, empty states and error handling."""

from __future__ import annotations

from datetime import date

import pytest

pytestmark = pytest.mark.functional

PUBLIC_PAGES = ["/", "/login", "/register", "/about", "/robots.txt"]
PROTECTED_PAGES = ["/dashboard", "/foods", "/history", "/profile", "/foods/new", "/account/password"]


class TestPublicPages:
    @pytest.mark.parametrize("path", PUBLIC_PAGES)
    def test_public_pages_render(self, client, path):
        response = client.get(path)
        assert response.status_code == 200

    def test_the_landing_page_states_the_food_count(self, client):
        body = client.get("/").get_data(as_text=True)
        assert "36 foods" in body

    def test_the_about_page_documents_the_calculations(self, client):
        body = client.get("/about").get_data(as_text=True)
        for phrase in ("carbohydrate budget", "Meal Balance Score", "Mifflin-St Jeor",
                       "Comfortable", "Over budget", "USDA", "IFCT"):
            assert phrase in body, phrase

    def test_the_about_page_lists_the_scoring_reference_values(self, client):
        body = client.get("/about").get_data(as_text=True)
        assert "Protein adequacy" in body
        assert "per 100 kcal" in body

    def test_robots_disallows_indexing(self, client):
        assert "Disallow: /" in client.get("/robots.txt").get_data(as_text=True)

    def test_every_page_carries_a_csrf_meta_tag(self, client):
        body = client.get("/login").get_data(as_text=True)
        assert 'name="csrf-token"' in body


class TestProtectedPages:
    @pytest.mark.parametrize("path", PROTECTED_PAGES)
    def test_signed_out_users_are_redirected_to_sign_in(self, client, path):
        response = client.get(path)
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]

    @pytest.mark.parametrize("path", PROTECTED_PAGES)
    def test_signed_in_users_can_reach_every_page(self, auth_client, path):
        assert auth_client.get(path).status_code == 200

    def test_the_navigation_changes_when_signed_in(self, client, auth_client):
        assert b"nav-login" in client.get("/").data
        assert b"logout-button" in auth_client.get("/dashboard").data

    def test_the_landing_page_redirects_a_signed_in_user_to_the_dashboard(self, auth_client):
        response = auth_client.get("/")
        assert response.status_code == 302
        assert "/dashboard" in response.headers["Location"]


class TestEmptyStates:
    def test_the_dashboard_explains_an_empty_day(self, auth_client):
        body = auth_client.get("/dashboard").get_data(as_text=True)
        assert 'data-testid="dashboard-empty-state"' in body
        assert "Nothing logged on this date yet" in body

    def test_each_empty_meal_says_so(self, auth_client):
        body = auth_client.get("/dashboard").get_data(as_text=True)
        for meal in ("breakfast", "lunch", "dinner", "snack"):
            assert f'data-testid="meal-{meal}-empty"' in body

    def test_the_progress_page_explains_an_empty_window(self, auth_client):
        body = auth_client.get("/history").get_data(as_text=True)
        assert 'data-testid="history-empty-state"' in body
        assert "No meals logged in this window" in body

    def test_food_search_explains_no_matches(self, auth_client):
        body = auth_client.get("/foods?q=zzzzznotafood").get_data(as_text=True)
        assert 'data-testid="foods-empty-state"' in body
        assert "No foods matched" in body

    def test_the_custom_food_scope_explains_having_none(self, auth_client):
        body = auth_client.get("/foods?scope=custom").get_data(as_text=True)
        assert "not created any custom foods" in body

    def test_the_balance_score_explains_having_too_little_data(self, auth_client):
        body = auth_client.get("/dashboard").get_data(as_text=True)
        assert 'data-testid="balance-empty"' in body
        assert "Not enough data to score" in body

    def test_a_user_without_goals_is_told_how_to_set_them(self, app):
        from app.extensions import db
        from app.models import User
        from tests.conftest import create_user, sign_in

        user_id, email = create_user(app, "nogoal@example.test", with_goals=False)
        with app.app_context():
            user = db.session.get(User, user_id)
            db.session.delete(user.goal)
            db.session.commit()
        client = app.test_client()
        sign_in(client, email)
        body = client.get("/dashboard").get_data(as_text=True)
        assert 'data-testid="no-goals-notice"' in body


class TestErrorHandling:
    def test_an_unknown_page_renders_a_404(self, client):
        response = client.get("/no/such/page")
        assert response.status_code == 404
        body = response.get_data(as_text=True)
        assert 'data-testid="error-page"' in body
        assert "ERROR 404" in body

    def test_an_unknown_api_path_returns_json(self, client):
        response = client.get("/api/v1/nope")
        assert response.status_code == 404
        assert response.is_json
        assert "error" in response.get_json()

    def test_a_404_page_offers_a_way_back(self, auth_client):
        body = auth_client.get("/no/such/page").get_data(as_text=True)
        assert "/dashboard" in body

    def test_a_forbidden_action_renders_a_403_page(self, auth_client, food_id):
        # Library foods cannot be edited; the HTML route surfaces that as a 403.
        response = auth_client.get(f"/foods/{food_id}/edit")
        assert response.status_code == 403
        assert "ERROR 403" in response.get_data(as_text=True)

    def test_a_method_that_is_not_allowed_is_reported_cleanly(self, client):
        response = client.get("/logout")
        assert response.status_code in (302, 405)

    def test_an_api_validation_error_has_a_stable_shape(self, auth_client):
        response = auth_client.post("/api/v1/entries", json={})
        assert response.status_code == 400
        error = response.get_json()["error"]
        assert set(error) >= {"code", "message", "fields"}
        assert error["code"] == "validation_error"
        for item in error["fields"]:
            assert set(item) == {"field", "code", "message"}

    def test_error_messages_are_written_for_people(self, auth_client, food_id):
        response = auth_client.post(
            "/api/v1/entries",
            json={"food_id": food_id, "meal_type": "lunch", "quantity": 0,
                  "unit": "serving", "log_date": date.today().isoformat()},
        )
        message = response.get_json()["error"]["fields"][0]["message"]
        assert message.endswith(".")
        assert "0.1" in message


class TestFoodPages:
    def test_the_search_page_lists_results(self, auth_client):
        body = auth_client.get("/foods?q=dal").get_data(as_text=True)
        assert 'data-testid="food-results"' in body
        assert "Dal tadka (toor dal)" in body

    def test_the_search_page_shows_a_result_count(self, auth_client):
        body = auth_client.get("/foods?q=dal").get_data(as_text=True)
        assert 'data-testid="result-count"' in body

    def test_the_detail_page_shows_both_bases(self, auth_client, food_id):
        body = auth_client.get(f"/foods/{food_id}").get_data(as_text=True)
        assert "Per serving" in body
        assert "Per 100 g" in body
        assert 'data-testid="food-provenance"' in body

    def test_the_detail_page_offers_a_quick_add_form(self, auth_client, food_id):
        body = auth_client.get(f"/foods/{food_id}").get_data(as_text=True)
        assert 'data-testid="quick-add-form"' in body

    def test_an_unknown_food_page_is_a_404(self, auth_client):
        assert auth_client.get("/foods/999999").status_code == 404

    def test_the_new_food_form_lists_every_nutrient(self, auth_client):
        body = auth_client.get("/foods/new").get_data(as_text=True)
        for key in ("calories", "carbs_g", "protein_g", "fat_g", "sugar_g", "fiber_g", "sodium_mg"):
            assert f'data-testid="field-{key}"' in body

    def test_the_new_food_form_reports_errors_inline(self, auth_client):
        response = auth_client.post("/foods/new", data={"name": "x", "serving_size_g": 0})
        assert response.status_code == 400
        body = response.get_data(as_text=True)
        assert 'data-testid="error-name"' in body
        assert 'data-testid="form-error-summary"' in body

    def test_pagination_appears_when_needed(self, auth_client):
        body = auth_client.get("/foods?per_page=5").get_data(as_text=True)
        assert 'data-testid="pagination"' in body
        assert 'data-testid="page-next"' in body


class TestAccessibilityBasics:
    @pytest.mark.parametrize("path", ["/", "/login", "/dashboard", "/foods", "/history", "/profile"])
    def test_pages_declare_a_language_and_a_title(self, auth_client, path):
        body = auth_client.get(path, follow_redirects=True).get_data(as_text=True)
        assert '<html lang="en"' in body
        assert "<title>" in body

    def test_pages_provide_a_skip_link(self, auth_client):
        assert 'class="skip-link"' in auth_client.get("/dashboard").get_data(as_text=True)

    def test_the_carb_gauge_has_a_text_alternative(self, auth_client, logger, food_id):
        logger(food_id)
        body = auth_client.get("/dashboard").get_data(as_text=True)
        assert 'role="img"' in body
        assert "grams of carbohydrate used out of" in body

    def test_charts_are_paired_with_a_table(self, auth_client, logger, food_id):
        logger(food_id)
        body = auth_client.get("/history").get_data(as_text=True)
        assert 'data-chart="carbs"' in body
        assert 'data-testid="history-table"' in body

    def test_status_is_never_communicated_by_colour_alone(self, auth_client, logger, food_id):
        logger(food_id)
        body = auth_client.get("/dashboard").get_data(as_text=True)
        # The status badge always carries its label as text.
        assert 'data-testid="carb-status"' in body
        assert any(label in body for label in ("Comfortable", "On track", "Near limit", "Over budget"))
