"""Selenium WebDriver construction, in one place.

Driver/browser discovery order, each overridable by an environment variable so
the same suite runs on a laptop, in CI and in a container:

  browser   ``GLUCOTRACK_CHROME_BINARY``  ->  a bundled Chromium  ->  system Chrome
  driver    ``GLUCOTRACK_CHROMEDRIVER``   ->  the ``chromedriver_py`` wheel  ->
            Selenium Manager

Set ``GLUCOTRACK_E2E_HEADLESS=0`` to watch the tests run in a visible window.
"""

from __future__ import annotations

import glob
import os
import shutil
from typing import Optional

CHROME_CANDIDATES = (
    "/opt/pw-browsers/chromium-*/chrome-linux/chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)

DRIVER_CANDIDATES = (
    "/usr/local/bin/chromedriver",
    "/usr/bin/chromedriver",
)


class DriverUnavailable(RuntimeError):
    """Raised when no usable browser/driver pair can be found."""


def find_chrome_binary() -> Optional[str]:
    override = os.environ.get("GLUCOTRACK_CHROME_BINARY")
    if override:
        return override if os.path.exists(override) else None
    for pattern in CHROME_CANDIDATES:
        matches = sorted(glob.glob(pattern), reverse=True)
        for match in matches:
            if os.path.exists(match):
                return match
    for name in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


def find_chromedriver() -> Optional[str]:
    override = os.environ.get("GLUCOTRACK_CHROMEDRIVER")
    if override:
        return override if os.path.exists(override) else None
    try:
        from chromedriver_py import binary_path  # type: ignore

        if os.path.exists(binary_path):
            return binary_path
    except Exception:
        pass
    for path in DRIVER_CANDIDATES:
        if os.path.exists(path):
            return path
    return shutil.which("chromedriver")


def is_headless() -> bool:
    return os.environ.get("GLUCOTRACK_E2E_HEADLESS", "1") != "0"


def build_driver(width: int = 1366, height: int = 900):
    """Create a Chrome WebDriver, or raise :class:`DriverUnavailable`."""
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
    except ImportError as error:  # pragma: no cover
        raise DriverUnavailable(f"selenium is not installed: {error}") from error

    options = Options()
    binary = find_chrome_binary()
    if binary:
        options.binary_location = binary
    if is_headless():
        options.add_argument("--headless=new")
    for argument in (
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--disable-gpu",
        "--disable-extensions",
        "--disable-search-engine-choice-screen",
        f"--window-size={width},{height}",
    ):
        options.add_argument(argument)
    options.set_capability("goog:loggingPrefs", {"browser": "ALL"})

    driver_path = find_chromedriver()
    try:
        if driver_path:
            driver = webdriver.Chrome(service=Service(executable_path=driver_path), options=options)
        else:
            driver = webdriver.Chrome(options=options)
    except Exception as error:  # pragma: no cover - environment dependent
        raise DriverUnavailable(
            "could not start Chrome for the browser tests.\n"
            f"  browser:      {binary or 'not found'}\n"
            f"  chromedriver: {driver_path or 'not found (Selenium Manager was tried)'}\n"
            "Install a matching chromedriver, for example:\n"
            "  pip install 'chromedriver-py==<your Chrome major version>.*'\n"
            "or point GLUCOTRACK_CHROMEDRIVER / GLUCOTRACK_CHROME_BINARY at them.\n"
            f"Underlying error: {error}"
        ) from error

    driver.set_window_size(width, height)
    driver.implicitly_wait(0)  # explicit waits only - implicit waits hide races
    driver.set_page_load_timeout(30)
    return driver


def describe_environment() -> str:
    return (
        f"chrome={find_chrome_binary() or 'not found'} "
        f"chromedriver={find_chromedriver() or 'not found'} "
        f"headless={is_headless()}"
    )
