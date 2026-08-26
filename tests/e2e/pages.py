"""Page-object helpers for the browser tests.

Keeping selectors and waits in one place is what stops Selenium tests turning
into a pile of brittle sleeps.  Every element is found by ``data-testid``, an
attribute that exists purely for testing, so a CSS or copy change cannot break
the suite by accident.

Every interaction waits for an explicit condition.  There are no
``time.sleep`` calls anywhere in this suite.
"""

from __future__ import annotations

from typing import List, Optional

from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

DEFAULT_TIMEOUT = 10


def testid(value: str) -> tuple:
    return (By.CSS_SELECTOR, f'[data-testid="{value}"]')


class GlucoTrackPage:
    def __init__(self, driver, base_url: str, timeout: int = DEFAULT_TIMEOUT) -> None:
        self.driver = driver
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    # ----------------------------------------------------------- navigation
    def visit(self, path: str = "/") -> "GlucoTrackPage":
        self.driver.get(self.base_url + path)
        self.wait_for_page_ready()
        return self

    def wait_for_page_ready(self) -> None:
        self.wait.until(
            lambda driver: driver.execute_script("return document.readyState") == "complete"
        )

    @property
    def wait(self) -> WebDriverWait:
        return WebDriverWait(self.driver, self.timeout)

    @property
    def url(self) -> str:
        return self.driver.current_url

    @property
    def path(self) -> str:
        return self.driver.current_url[len(self.base_url):].split("?")[0]

    # -------------------------------------------------------------- finding
    def find(self, test_id: str):
        return self.wait.until(EC.presence_of_element_located(testid(test_id)))

    def find_visible(self, test_id: str):
        return self.wait.until(EC.visibility_of_element_located(testid(test_id)))

    def find_all(self, test_id: str) -> List:
        return self.driver.find_elements(*testid(test_id))

    def exists(self, test_id: str) -> bool:
        return bool(self.driver.find_elements(*testid(test_id)))

    def text_of(self, test_id: str) -> str:
        return self.find(test_id).text.strip()

    def click(self, test_id: str) -> "GlucoTrackPage":
        element = self.wait.until(EC.element_to_be_clickable(testid(test_id)))
        self.driver.execute_script("arguments[0].scrollIntoView({block:'center'});", element)
        element.click()
        return self

    def submit(self, test_id: str) -> "GlucoTrackPage":
        """Click something that navigates, then wait for the new document.

        Waiting for the old ``<html>`` element to go stale is the reliable
        signal: ``document.readyState`` can still read "complete" for the page
        being replaced, which is exactly the race that makes browser suites
        flaky.
        """
        old_root = self.driver.find_element(By.TAG_NAME, "html")
        self.click(test_id)
        try:
            self.wait.until(EC.staleness_of(old_root))
        except TimeoutException:  # the click did not navigate; that may be fine
            pass
        self.wait_for_page_ready()
        return self

    def fill(self, test_id: str, value) -> "GlucoTrackPage":
        element = self.find_visible(test_id)
        element.clear()
        element.send_keys(str(value))
        return self

    def select(self, test_id: str, value: str) -> "GlucoTrackPage":
        Select(self.find_visible(test_id)).select_by_value(value)
        return self

    def wait_for_path(self, expected: str) -> None:
        self.wait.until(lambda driver: expected in driver.current_url)

    def wait_until_gone(self, test_id: str) -> None:
        self.wait.until(EC.invisibility_of_element_located(testid(test_id)))

    def wait_for_text(self, test_id: str, snippet: str) -> None:
        self.wait.until(EC.text_to_be_present_in_element(testid(test_id), snippet))

    # Sources worth failing a test over. "network" is excluded because a
    # deliberate 401 or 400 response (which several tests provoke on purpose) is
    # logged there and is not a client-side defect.
    FATAL_LOG_SOURCES = {"javascript", "security", "rendering", "other"}

    def drain_console(self) -> None:
        """Empty the browser log, so a test only sees its own messages."""
        try:
            self.driver.get_log("browser")
        except Exception:  # pragma: no cover - not every driver exposes logs
            pass

    def console_errors(self) -> List[str]:
        try:
            entries = self.driver.get_log("browser")
        except Exception:  # pragma: no cover - not every driver exposes logs
            return []
        return [
            entry["message"]
            for entry in entries
            if entry["level"] == "SEVERE" and entry.get("source") in self.FATAL_LOG_SOURCES
        ]

    # ------------------------------------------------------------ workflows
    def register(self, name: str, email: str, password: str) -> "GlucoTrackPage":
        self.visit("/register")
        self.fill("register-name", name)
        self.fill("register-email", email)
        self.fill("register-password", password)
        self.fill("register-confirm", password)
        self.submit("register-submit")
        return self

    def sign_in(self, email: str, password: str) -> "GlucoTrackPage":
        self.visit("/login")
        self.fill("login-email", email)
        self.fill("login-password", password)
        self.submit("login-submit")
        self.wait_for_path("/dashboard")
        return self

    def sign_out(self) -> "GlucoTrackPage":
        self.submit("logout-button")
        return self

    def open_dashboard(self, date: Optional[str] = None) -> "GlucoTrackPage":
        return self.visit(f"/dashboard?date={date}" if date else "/dashboard")

    def add_food_to_meal(self, meal: str, search_term: str, quantity=None, unit=None) -> "GlucoTrackPage":
        """Drive the add-food dialog exactly as a person would."""
        self.click(f"add-to-{meal}")
        self.find_visible("food-search-input").send_keys(search_term)
        # The result list is populated asynchronously from /api/v1/foods.
        self.wait.until(
            lambda driver: driver.find_elements(
                By.CSS_SELECTOR, '[data-testid="food-search-results"] button.search-result'
            )
        )
        self.driver.find_elements(
            By.CSS_SELECTOR, '[data-testid="food-search-results"] button.search-result'
        )[0].click()
        self.find_visible("add-quantity")
        if quantity is not None:
            self.fill("add-quantity", quantity)
        if unit is not None:
            self.select("add-unit", unit)
        self.wait.until(lambda driver: self.find("add-food-submit").is_enabled())
        self.submit("add-food-submit")
        return self

    def quick_add_from_detail_page(self, meal: str, quantity=1, unit="serving") -> "GlucoTrackPage":
        self.select("quick-meal", meal)
        self.fill("quick-quantity", quantity)
        self.select("quick-unit", unit)
        self.submit("quick-add-submit")
        return self

    def search_foods(self, term: str) -> "GlucoTrackPage":
        self.visit("/foods")
        self.fill("search-input", term)
        self.submit("search-submit")
        return self

    def entry_rows(self, meal: str) -> List:
        try:
            block = self.driver.find_element(*testid(f"meal-{meal}"))
        except NoSuchElementException:
            return []
        return block.find_elements(By.CSS_SELECTOR, "li.entry")

    def flash_messages(self) -> List[str]:
        if not self.exists("flash-messages"):
            return []
        return [
            element.text.strip()
            for element in self.find("flash-messages").find_elements(By.CSS_SELECTOR, ".alert")
        ]

    def carb_percent(self) -> float:
        return float(self.find("carb-gauge").get_attribute("data-percent"))

    def carb_status(self) -> str:
        return self.find("carb-gauge").get_attribute("data-status")

    def balance_score(self, test_id: str = "day-balance") -> Optional[int]:
        container = self.find(test_id)
        try:
            value = container.find_element(*testid("balance-value")).text
        except NoSuchElementException:
            return None
        return int(value.split("/")[0].strip())

    def total(self, nutrient: str) -> float:
        raw = self.text_of(f"total-{nutrient}")
        for unit in ("kcal", "mg", "g"):
            raw = raw.replace(unit, "")
        return float(raw.replace(",", "").strip())

    def wait_for_chart(self, kind: str) -> None:
        self.wait.until(
            lambda driver: driver.find_elements(By.CSS_SELECTOR, f'[data-chart="{kind}"][data-rendered="true"]')
        )

    def chart_bars(self, kind: str) -> List:
        return self.driver.find_elements(By.CSS_SELECTOR, f'[data-chart="{kind}"] svg path')
