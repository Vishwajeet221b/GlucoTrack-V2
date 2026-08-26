"""Browser tests for logging, editing and deleting meals, and the carb budget."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from selenium.webdriver.common.by import By

pytestmark = [pytest.mark.e2e, pytest.mark.regression]

TODAY = date.today().isoformat()
YESTERDAY = (date.today() - timedelta(days=1)).isoformat()


class TestAddFoodDialog:
    def test_the_dialog_opens_from_a_meal(self, signed_in):
        signed_in.open_dashboard()
        signed_in.click("add-to-breakfast")
        assert signed_in.find_visible("food-search-input").is_displayed()
        assert "breakfast" in signed_in.text_of("add-food-dialog").lower()

    def test_searching_shows_matching_foods(self, signed_in):
        signed_in.open_dashboard()
        signed_in.click("add-to-lunch")
        signed_in.find_visible("food-search-input").send_keys("paneer")
        signed_in.wait.until(
            lambda driver: driver.find_elements(
                By.CSS_SELECTOR, '[data-testid="food-search-results"] button.search-result'
            )
        )
        options = signed_in.driver.find_elements(
            By.CSS_SELECTOR, '[data-testid="food-search-results"] button.search-result'
        )
        assert options
        assert "paneer" in options[0].text.lower()

    def test_choosing_a_food_reveals_the_quantity_controls_and_a_preview(self, signed_in):
        signed_in.open_dashboard()
        signed_in.click("add-to-lunch")
        signed_in.find_visible("food-search-input").send_keys("paneer")
        signed_in.wait.until(
            lambda driver: driver.find_elements(
                By.CSS_SELECTOR, '[data-testid="food-search-results"] button.search-result'
            )
        )
        signed_in.driver.find_elements(
            By.CSS_SELECTOR, '[data-testid="food-search-results"] button.search-result'
        )[0].click()
        assert signed_in.find_visible("add-quantity").is_displayed()
        # The preview is fetched from /api/v1/foods/<id>/preview.
        signed_in.wait.until(lambda driver: signed_in.find("add-food-preview").is_displayed())
        assert signed_in.exists("preview-carbs_g")

    def test_the_submit_button_stays_disabled_until_a_food_is_chosen(self, signed_in):
        signed_in.open_dashboard()
        signed_in.click("add-to-dinner")
        assert signed_in.find("add-food-submit").get_attribute("disabled")

    def test_a_search_with_no_matches_says_so(self, signed_in):
        signed_in.open_dashboard()
        signed_in.click("add-to-snack")
        signed_in.find_visible("food-search-input").send_keys("zzzznotarealfood")
        signed_in.wait.until(lambda driver: signed_in.exists("food-search-empty"))
        assert "No foods matched" in signed_in.text_of("food-search-empty")


class TestLoggingAMeal:
    def test_logging_a_food_updates_the_meal_and_the_totals(self, signed_in):
        signed_in.open_dashboard()
        assert signed_in.total("calories") == 0

        signed_in.add_food_to_meal("breakfast", "Idli, steamed", quantity=2)

        assert any("Added" in message for message in signed_in.flash_messages())
        rows = signed_in.entry_rows("breakfast")
        assert len(rows) == 1
        assert "Idli" in rows[0].text
        assert signed_in.total("calories") > 0
        assert signed_in.total("carbs_g") > 0

    def test_each_meal_keeps_its_own_entries(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("breakfast", "Idli, steamed")
        signed_in.add_food_to_meal("lunch", "Dal tadka")
        signed_in.add_food_to_meal("dinner", "Chapati / roti")

        assert len(signed_in.entry_rows("breakfast")) == 1
        assert len(signed_in.entry_rows("lunch")) == 1
        assert len(signed_in.entry_rows("dinner")) == 1
        assert len(signed_in.entry_rows("snack")) == 0
        assert signed_in.exists("meal-snack-empty")

    def test_a_meal_shows_its_own_balance_score_once_it_has_food(self, signed_in):
        signed_in.open_dashboard()
        assert not signed_in.exists("meal-lunch-score")
        signed_in.add_food_to_meal("lunch", "Dal tadka")
        assert signed_in.exists("meal-lunch-score")
        assert "Score" in signed_in.text_of("meal-lunch-score")

    def test_the_day_score_appears_once_there_is_enough_food(self, signed_in):
        signed_in.open_dashboard()
        assert signed_in.exists("balance-empty")
        signed_in.add_food_to_meal("lunch", "Dal tadka")
        score = signed_in.balance_score("day-balance")
        assert score is not None and 0 <= score <= 100

    def test_quantity_changes_the_recorded_amount(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Chapati / roti", quantity=3)
        row_text = signed_in.entry_rows("lunch")[0].text
        assert "3 servings" in row_text

    def test_logging_in_grams_is_possible(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("snack", "Almonds", quantity=50, unit="g")
        assert "50 g" in signed_in.entry_rows("snack")[0].text

    def test_the_empty_state_disappears_once_something_is_logged(self, signed_in):
        signed_in.open_dashboard()
        assert signed_in.exists("dashboard-empty-state")
        signed_in.add_food_to_meal("lunch", "Dal tadka")
        assert not signed_in.exists("dashboard-empty-state")


class TestQuickAddFromFoodPage:
    def test_a_food_can_be_logged_from_its_detail_page(self, signed_in):
        signed_in.search_foods("Palak paneer")
        signed_in.driver.find_elements(By.CSS_SELECTOR, "[data-testid^='food-link-']")[0].click()
        signed_in.wait_for_page_ready()
        assert "Palak paneer" in signed_in.text_of("food-name")

        signed_in.quick_add_from_detail_page("dinner", quantity=1)
        assert "/dashboard" in signed_in.url
        assert len(signed_in.entry_rows("dinner")) == 1

    def test_the_detail_page_shows_provenance(self, signed_in):
        signed_in.search_foods("Chapati")
        signed_in.driver.find_elements(By.CSS_SELECTOR, "[data-testid^='food-link-']")[0].click()
        signed_in.wait_for_page_ready()
        assert signed_in.exists("food-provenance")
        assert signed_in.exists("nutrition-table")


class TestEditingAndDeleting:
    def test_an_entry_can_be_edited(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Chapati / roti", quantity=1)
        before = signed_in.total("carbs_g")

        signed_in.entry_rows("lunch")[0].find_element(
            By.CSS_SELECTOR, "[data-testid^='edit-entry-']"
        ).click()
        signed_in.wait_for_page_ready()
        assert signed_in.exists("entry-form-heading")

        signed_in.fill("edit-quantity", 3)
        signed_in.submit("save-entry")

        assert "/dashboard" in signed_in.url
        after = signed_in.total("carbs_g")
        assert after == pytest.approx(before * 3, abs=0.5)

    def test_an_entry_can_be_moved_to_another_meal(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Chapati / roti")
        signed_in.entry_rows("lunch")[0].find_element(
            By.CSS_SELECTOR, "[data-testid^='edit-entry-']"
        ).click()
        signed_in.wait_for_page_ready()
        signed_in.select("edit-meal", "dinner")
        signed_in.submit("save-entry")
        assert len(signed_in.entry_rows("lunch")) == 0
        assert len(signed_in.entry_rows("dinner")) == 1

    @pytest.mark.negative
    def test_an_invalid_edit_is_rejected_with_a_message(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Chapati / roti")
        signed_in.entry_rows("lunch")[0].find_element(
            By.CSS_SELECTOR, "[data-testid^='edit-entry-']"
        ).click()
        signed_in.wait_for_page_ready()
        signed_in.fill("edit-quantity", -5)
        signed_in.submit("save-entry")
        assert signed_in.exists("error-quantity")
        assert "at least" in signed_in.text_of("error-quantity")

    def test_an_entry_can_be_deleted(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("snack", "Almonds")
        assert len(signed_in.entry_rows("snack")) == 1

        delete_button = signed_in.entry_rows("snack")[0].find_element(
            By.CSS_SELECTOR, "[data-testid^='delete-entry-']"
        )
        old_root = signed_in.driver.find_element(By.TAG_NAME, "html")
        delete_button.click()
        signed_in.driver.switch_to.alert.accept()  # the confirm() dialog
        signed_in.wait.until(lambda driver: old_root.id != driver.find_element(By.TAG_NAME, "html").id)
        signed_in.wait_for_page_ready()

        assert len(signed_in.entry_rows("snack")) == 0
        assert signed_in.total("calories") == 0

    def test_cancelling_the_delete_confirmation_keeps_the_entry(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("snack", "Almonds")
        signed_in.entry_rows("snack")[0].find_element(
            By.CSS_SELECTOR, "[data-testid^='delete-entry-']"
        ).click()
        signed_in.driver.switch_to.alert.dismiss()
        assert len(signed_in.entry_rows("snack")) == 1


class TestCarbohydrateBudget:
    def test_the_gauge_starts_empty(self, signed_in):
        signed_in.open_dashboard()
        assert signed_in.carb_percent() == 0.0
        assert signed_in.carb_status() == "comfortable"
        assert signed_in.text_of("carb-target").startswith("200")

    def test_logging_food_moves_the_gauge(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Rice, cooked, plain", quantity=1)
        assert signed_in.carb_percent() > 0
        consumed = float(signed_in.text_of("carb-consumed").replace("g", "").strip())
        assert consumed > 0

    def test_the_remaining_amount_falls_as_food_is_added(self, signed_in):
        signed_in.open_dashboard()
        first = float(signed_in.text_of("carb-remaining").replace("g", "").strip())
        signed_in.add_food_to_meal("lunch", "Rice, cooked, plain", quantity=1)
        second = float(signed_in.text_of("carb-remaining").replace("g", "").strip())
        assert second < first

    def test_going_over_the_budget_is_shown_clearly(self, signed_in):
        signed_in.open_dashboard()
        # The goal is 200 g; 900 g of cooked rice is far past it.
        signed_in.add_food_to_meal("lunch", "Rice, cooked, plain", quantity=900, unit="g")
        assert signed_in.carb_percent() > 100
        assert signed_in.carb_status() == "over_budget"
        assert signed_in.text_of("carb-status") == "Over budget"
        assert "past your daily carbohydrate target" in signed_in.text_of("carb-message")

    def test_the_status_badge_carries_text_not_just_colour(self, signed_in):
        signed_in.open_dashboard()
        assert signed_in.text_of("carb-status") in {
            "Comfortable", "On track", "Near limit", "Over budget"
        }

    def test_net_carbohydrate_is_shown(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Dal tadka")
        assert signed_in.exists("net-carbs")


class TestDateNavigation:
    def test_yesterday_can_be_reached_and_is_separate(self, signed_in):
        signed_in.open_dashboard()
        signed_in.add_food_to_meal("lunch", "Chapati / roti")
        assert signed_in.total("calories") > 0

        signed_in.submit("prev-day")
        assert YESTERDAY in signed_in.url
        assert signed_in.total("calories") == 0
        assert signed_in.exists("dashboard-empty-state")

    def test_the_next_day_link_is_absent_on_today(self, signed_in):
        signed_in.open_dashboard()
        assert signed_in.exists("next-day-disabled")
        assert not signed_in.exists("next-day")

    def test_the_next_day_link_appears_on_a_past_day(self, signed_in):
        signed_in.open_dashboard(YESTERDAY)
        assert signed_in.exists("next-day")

    def test_the_date_picker_navigates(self, signed_in):
        signed_in.open_dashboard()
        assert signed_in.find("date-picker").get_attribute("value") == TODAY
        signed_in.driver.execute_script(
            "arguments[0].value = arguments[1];", signed_in.find("date-picker"), YESTERDAY
        )
        signed_in.submit("date-go")
        assert YESTERDAY in signed_in.url
