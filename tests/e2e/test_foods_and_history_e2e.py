"""Browser tests for food search, custom foods, the profile and the progress page."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from selenium.webdriver.common.by import By

pytestmark = [pytest.mark.e2e, pytest.mark.regression]


class TestFoodSearchPage:
    def test_searching_narrows_the_results(self, signed_in):
        signed_in.visit("/foods")
        everything = signed_in.text_of("result-count")
        signed_in.search_foods("paneer")
        narrowed = signed_in.text_of("result-count")
        assert narrowed != everything
        assert "paneer" in narrowed.lower()

    def test_results_link_to_the_detail_page(self, signed_in):
        signed_in.search_foods("Idli")
        links = signed_in.driver.find_elements(By.CSS_SELECTOR, "[data-testid^='food-link-']")
        assert links
        links[0].click()
        signed_in.wait_for_page_ready()
        assert "Idli" in signed_in.text_of("food-name")

    def test_the_category_filter_works(self, signed_in):
        signed_in.visit("/foods")
        signed_in.select("category-select", "Fruits")
        signed_in.submit("search-submit")
        rows = signed_in.driver.find_elements(By.CSS_SELECTOR, "[data-testid^='food-row-']")
        assert rows
        for row in rows[:5]:
            assert "Fruits" in row.text

    def test_no_matches_shows_a_helpful_empty_state(self, signed_in):
        signed_in.search_foods("zzzznotarealfood")
        assert signed_in.exists("foods-empty-state")
        assert "No foods matched" in signed_in.text_of("foods-empty-state")

    def test_pagination_moves_between_pages(self, signed_in):
        signed_in.visit("/foods?per_page=10")
        assert signed_in.exists("pagination")
        first_page = signed_in.driver.find_element(By.CSS_SELECTOR, "[data-testid^='food-row-']").text
        signed_in.submit("page-next")
        second_page = signed_in.driver.find_element(By.CSS_SELECTOR, "[data-testid^='food-row-']").text
        assert first_page != second_page
        assert signed_in.exists("page-prev")

    def test_clearing_the_filters_restores_the_full_list(self, signed_in):
        signed_in.search_foods("paneer")
        signed_in.submit("clear-search")
        assert signed_in.find("search-input").get_attribute("value") == ""


class TestCustomFoods:
    def _unique_name(self):
        return f"Test Sweet {uuid.uuid4().hex[:6]}"

    def test_a_custom_food_can_be_created_and_then_logged(self, signed_in):
        name = self._unique_name()
        signed_in.visit("/foods/new")
        signed_in.fill("field-name", name)
        signed_in.select("field-category", "Indian Dishes")
        signed_in.fill("field-serving-description", "1 piece")
        signed_in.fill("field-serving-size", 40)
        for field, value in (
            ("calories", 380), ("carbs_g", 50), ("protein_g", 6),
            ("fat_g", 17), ("sugar_g", 35), ("fiber_g", 3), ("sodium_mg", 45),
        ):
            signed_in.fill(f"field-{field}", value)
        signed_in.submit("save-food")

        assert name in signed_in.text_of("food-name")
        assert any("added to your custom foods" in message for message in signed_in.flash_messages())

        signed_in.quick_add_from_detail_page("snack", quantity=2)
        assert len(signed_in.entry_rows("snack")) == 1
        assert name in signed_in.entry_rows("snack")[0].text

    @pytest.mark.negative
    def test_impossible_values_are_rejected_with_field_messages(self, signed_in):
        signed_in.visit("/foods/new")
        signed_in.fill("field-name", "x")
        signed_in.fill("field-serving-size", 0)
        for field, value in (
            ("calories", 100), ("carbs_g", 10), ("protein_g", 5),
            ("fat_g", 3), ("sugar_g", 2), ("fiber_g", 1), ("sodium_mg", 10),
        ):
            signed_in.fill(f"field-{field}", value)
        signed_in.submit("save-food")

        assert signed_in.exists("form-error-summary")
        assert signed_in.exists("error-name")
        assert signed_in.exists("error-serving-size")

    @pytest.mark.negative
    def test_sugar_above_carbohydrate_is_rejected(self, signed_in):
        signed_in.visit("/foods/new")
        signed_in.fill("field-name", self._unique_name())
        signed_in.fill("field-serving-size", 50)
        for field, value in (
            ("calories", 300), ("carbs_g", 20), ("protein_g", 5),
            ("fat_g", 10), ("sugar_g", 60), ("fiber_g", 2), ("sodium_mg", 20),
        ):
            signed_in.fill(f"field-{field}", value)
        signed_in.submit("save-food")
        assert signed_in.exists("error-sugar_g")
        assert "more than total carbohydrate" in signed_in.text_of("error-sugar_g")

    def test_a_custom_food_can_be_edited(self, signed_in):
        name = self._unique_name()
        signed_in.visit("/foods/new")
        signed_in.fill("field-name", name)
        signed_in.fill("field-serving-size", 50)
        for field, value in (
            ("calories", 200), ("carbs_g", 20), ("protein_g", 5),
            ("fat_g", 8), ("sugar_g", 10), ("fiber_g", 2), ("sodium_mg", 30),
        ):
            signed_in.fill(f"field-{field}", value)
        signed_in.submit("save-food")

        signed_in.submit("edit-food")
        signed_in.fill("field-calories", 250)
        signed_in.submit("save-food")
        assert "250" in signed_in.find("per-100g-calories").text

    def test_a_custom_food_can_be_deleted(self, signed_in):
        name = self._unique_name()
        signed_in.visit("/foods/new")
        signed_in.fill("field-name", name)
        signed_in.fill("field-serving-size", 50)
        for field, value in (
            ("calories", 200), ("carbs_g", 20), ("protein_g", 5),
            ("fat_g", 8), ("sugar_g", 10), ("fiber_g", 2), ("sodium_mg", 30),
        ):
            signed_in.fill(f"field-{field}", value)
        signed_in.submit("save-food")

        signed_in.click("delete-food")
        signed_in.driver.switch_to.alert.accept()
        signed_in.wait_for_page_ready()
        signed_in.search_foods(name)
        assert signed_in.exists("foods-empty-state")

    def test_a_library_food_offers_no_edit_or_delete_controls(self, signed_in):
        signed_in.search_foods("Chapati")
        signed_in.driver.find_elements(By.CSS_SELECTOR, "[data-testid^='food-link-']")[0].click()
        signed_in.wait_for_page_ready()
        assert not signed_in.exists("edit-food")
        assert not signed_in.exists("delete-food")

    def test_the_custom_scope_shows_only_the_users_own_foods(self, signed_in):
        signed_in.visit("/foods?scope=custom")
        assert signed_in.exists("foods-empty-state")
        assert "not created any custom foods" in signed_in.text_of("foods-empty-state")


class TestProfileAndGoals:
    def test_the_profile_can_be_saved_and_shows_a_bmi(self, signed_in):
        signed_in.visit("/profile")
        signed_in.fill("field-age", 41)
        signed_in.select("field-sex", "male")
        signed_in.fill("field-height", 178)
        signed_in.fill("field-weight", 84)
        signed_in.select("field-activity", "active")
        signed_in.select("field-goal-type", "lose")
        signed_in.submit("save-profile")

        assert any("profile has been saved" in message for message in signed_in.flash_messages())
        assert signed_in.exists("profile-bmi")
        assert "BMI" in signed_in.text_of("profile-bmi")

    @pytest.mark.negative
    def test_an_out_of_range_age_is_rejected(self, signed_in):
        signed_in.visit("/profile")
        signed_in.fill("field-age", 5)
        signed_in.submit("save-profile")
        assert signed_in.exists("error-age")
        assert "13" in signed_in.text_of("error-age")

    def test_goals_can_be_changed_and_the_budget_follows(self, signed_in):
        signed_in.visit("/profile")
        signed_in.fill("field-goal-carbs_g", 120)
        signed_in.fill("field-goal-calories", 1600)
        signed_in.fill("field-goal-protein_g", 90)
        signed_in.fill("field-goal-fat_g", 55)
        signed_in.fill("field-goal-sugar_g", 40)
        signed_in.fill("field-goal-fiber_g", 22)
        signed_in.fill("field-goal-sodium_mg", 1800)
        signed_in.submit("save-goals")

        signed_in.open_dashboard()
        assert signed_in.text_of("carb-target").startswith("120")

    @pytest.mark.negative
    def test_an_out_of_range_goal_is_rejected(self, signed_in):
        signed_in.visit("/profile")
        signed_in.fill("field-goal-calories", 10)
        signed_in.submit("save-goals")
        assert signed_in.exists("error-goal-calories")

    def test_the_suggested_goals_can_be_applied(self, signed_in):
        signed_in.visit("/profile")
        assert signed_in.exists("goal-suggestion")
        assert "Mifflin" in signed_in.text_of("goal-suggestion")
        signed_in.submit("apply-suggestion")
        assert any("set from your profile" in message for message in signed_in.flash_messages())
        assert signed_in.text_of("goal-source") == "recommended"


class TestProgressPage:
    def test_an_empty_window_explains_itself(self, signed_in):
        signed_in.visit("/history")
        assert signed_in.exists("history-empty-state")

    def test_charts_and_a_matching_table_appear_once_food_is_logged(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Rice, cooked, plain")
        signed_in.visit("/history")

        assert signed_in.exists("history-table")
        signed_in.wait_for_chart("carbs")
        signed_in.wait_for_chart("macros")
        assert signed_in.chart_bars("carbs"), "the carbohydrate chart drew no bars"
        assert signed_in.chart_bars("macros"), "the macronutrient chart drew no bars"

    def test_the_table_has_a_row_for_every_day_in_the_window(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Rice, cooked, plain")
        signed_in.visit("/history")
        for offset in range(7):
            day = (date.today() - timedelta(days=offset)).isoformat()
            assert signed_in.exists(f"history-row-{day}")

    def test_the_chart_and_the_table_show_the_same_number(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Rice, cooked, plain")
        dashboard_carbs = signed_in.total("carbs_g")

        signed_in.visit("/history")
        today = date.today().isoformat()
        table_value = float(signed_in.text_of(f"history-carbs-{today}"))
        assert table_value == pytest.approx(dashboard_carbs, abs=0.11)

        signed_in.wait_for_chart("carbs")
        bar = signed_in.driver.find_element(
            By.CSS_SELECTOR, f'[data-chart="carbs"] path[data-date="{today}"]'
        )
        assert float(bar.get_attribute("data-value")) == pytest.approx(dashboard_carbs, abs=0.11)

    def test_a_carb_status_badge_appears_for_each_logged_day(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Rice, cooked, plain")
        signed_in.visit("/history")
        today = date.today().isoformat()
        assert signed_in.exists(f"history-carb-status-{today}")
        assert "%" in signed_in.text_of(f"history-carb-status-{today}")

    def test_the_summary_tiles_report_the_window(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Rice, cooked, plain")
        signed_in.visit("/history")
        assert signed_in.text_of("days-logged").startswith("1")
        assert signed_in.exists("avg-carbs_g")

    def test_the_window_size_can_be_changed(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Rice, cooked, plain")
        signed_in.visit("/history")
        signed_in.select("history-days", "14")
        signed_in.submit("history-go")
        assert "14-day progress" in signed_in.text_of("history-heading")

    def test_a_table_row_links_back_to_that_days_dashboard(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Rice, cooked, plain")
        signed_in.visit("/history")
        today = date.today().isoformat()
        signed_in.driver.find_element(
            By.CSS_SELECTOR, f'[data-testid="history-row-{today}"] a'
        ).click()
        signed_in.wait_for_page_ready()
        assert "/dashboard" in signed_in.url


class TestThemeToggle:
    def test_the_theme_can_be_switched_and_persists(self, signed_in):
        signed_in.open_dashboard()
        before = signed_in.driver.execute_script(
            "return document.documentElement.getAttribute('data-theme')"
        )
        signed_in.driver.find_element(By.CSS_SELECTOR, "[data-theme-toggle]").click()
        after = signed_in.driver.execute_script(
            "return document.documentElement.getAttribute('data-theme')"
        )
        assert after in {"light", "dark"}
        assert after != before

        signed_in.visit("/history")
        persisted = signed_in.driver.execute_script(
            "return document.documentElement.getAttribute('data-theme')"
        )
        assert persisted == after
