#!/usr/bin/env python3
"""Take screenshots of every page for visual review.

    scripts/devserver.sh start 5055
    python scripts/shots.py --out /tmp/shots --base http://127.0.0.1:5055
"""

from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.e2e.driver import build_driver  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:5055")
    parser.add_argument("--out", default="/tmp/shots")
    parser.add_argument("--email", default="demo@glucotrack.test")
    parser.add_argument("--password", default="Demo1234")
    parser.add_argument("--dark", action="store_true")
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)

    driver = build_driver(width=1400, height=1100)
    try:
        from selenium.webdriver.common.by import By

        width = [1400]

        def shot(name: str, full: bool = True) -> None:
            time.sleep(0.7)
            if full:
                height = driver.execute_script("return document.body.scrollHeight")
                driver.set_window_size(width[0], min(int(height) + 90, 4400))
                time.sleep(0.5)
            path = os.path.join(args.out, name + ".png")
            driver.save_screenshot(path)
            driver.set_window_size(width[0], 1100)
            print("wrote", path)

        driver.get(args.base + "/")
        shot("01-landing")
        driver.get(args.base + "/login")
        driver.find_element(By.CSS_SELECTOR, "[data-testid=login-email]").send_keys(args.email)
        driver.find_element(By.CSS_SELECTOR, "[data-testid=login-password]").send_keys(args.password)
        driver.find_element(By.CSS_SELECTOR, "[data-testid=login-submit]").click()
        time.sleep(1.2)
        if args.dark:
            driver.find_element(By.CSS_SELECTOR, "[data-theme-toggle]").click()
            time.sleep(0.5)
        suffix = "-dark" if args.dark else ""
        shot("02-dashboard" + suffix)
        driver.get(args.base + "/history")
        shot("03-history" + suffix)
        driver.get(args.base + "/foods?q=dal")
        shot("04-foods" + suffix)
        driver.get(args.base + "/foods/1")
        shot("05-food-detail" + suffix)
        driver.get(args.base + "/profile")
        shot("06-profile" + suffix)
        driver.get(args.base + "/foods/new")
        shot("07-new-food" + suffix)
        driver.get(args.base + "/about")
        shot("08-about" + suffix)
        driver.get(args.base + "/dashboard")
        driver.find_element(By.CSS_SELECTOR, "[data-testid=add-to-lunch]").click()
        time.sleep(0.4)
        driver.find_element(By.CSS_SELECTOR, "[data-testid=food-search-input]").send_keys("paneer")
        time.sleep(1.0)
        shot("09-add-dialog" + suffix, full=False)
        width[0] = 430
        driver.set_window_size(430, 900)
        driver.get(args.base + "/dashboard")
        shot("10-mobile-dashboard" + suffix)
        driver.get(args.base + "/history")
        shot("11-mobile-history" + suffix)

        severe = [entry for entry in driver.get_log("browser") if entry["level"] == "SEVERE"]
        print(f"severe console messages: {len(severe)}")
        for entry in severe[:6]:
            print("  ", entry["message"][:200])
        return 0
    finally:
        driver.quit()


if __name__ == "__main__":
    raise SystemExit(main())
