"""Performance tests: response-time and query-count budgets.

Two kinds of assertion are used, deliberately:

  * **Wall-clock budgets** are generous, because a shared CI machine is not a
    benchmark rig. They catch order-of-magnitude regressions (a page that goes
    from 30 ms to 3 s), not small drifts.
  * **Query-count budgets** are tight, because they are hardware-independent.
    They are what actually catch the classic N+1 defect: a dashboard that issues
    one query per log entry still *feels* fast with 5 entries and falls over
    with 500.

The full food library is used here, not the small test fixture, so the numbers
mean something.
"""

from __future__ import annotations

import statistics
import time
from datetime import date, timedelta

import pytest
from sqlalchemy import event

from app.extensions import db

pytestmark = [pytest.mark.performance, pytest.mark.slow]

# Budgets in milliseconds. Generous on purpose - see the module docstring.
SEARCH_BUDGET_MS = 400
DASHBOARD_BUDGET_MS = 800
HISTORY_BUDGET_MS = 1200
PAGE_BUDGET_MS = 1500


class QueryCounter:
    """Counts SQL statements issued while it is active."""

    def __init__(self, engine):
        self.engine = engine
        self.statements = []

    def __enter__(self):
        event.listen(self.engine, "before_cursor_execute", self._record)
        return self

    def __exit__(self, *exc_info):
        event.remove(self.engine, "before_cursor_execute", self._record)
        return False

    def _record(self, conn, cursor, statement, parameters, context, executemany):
        self.statements.append(statement)

    @property
    def count(self):
        return len(self.statements)


def timed(callable_, repeats=5):
    """Median duration in milliseconds over ``repeats`` runs."""
    durations = []
    for _ in range(repeats):
        start = time.perf_counter()
        result = callable_()
        durations.append((time.perf_counter() - start) * 1000)
    return statistics.median(durations), result


@pytest.fixture(scope="module")
def perf_client(full_app):
    """A signed-in client on the application seeded with the whole library."""
    from tests.conftest import create_user, sign_in

    _, email = create_user(full_app, "perf@example.test", goals={"carbs_g": 250})
    client = full_app.test_client()
    assert sign_in(client, email).status_code == 200
    return client


@pytest.fixture(scope="module")
def busy_client(full_app):
    """A user with a heavy log: 30 days x 12 entries = 360 rows."""
    from sqlalchemy import select

    from app.models import Food, MealEntry
    from tests.conftest import create_user, sign_in

    user_id, email = create_user(full_app, "busy@example.test")
    with full_app.app_context():
        food_ids = list(
            db.session.execute(select(Food.id).where(Food.owner_id.is_(None)).limit(12)).scalars()
        )
        meals = ("breakfast", "lunch", "dinner", "snack")
        for offset in range(30):
            day = date.today() - timedelta(days=offset)
            for index, food_id in enumerate(food_ids):
                db.session.add(
                    MealEntry(
                        user_id=user_id,
                        food_id=food_id,
                        log_date=day,
                        meal_type=meals[index % 4],
                        quantity=1,
                        unit="serving",
                    )
                )
        db.session.commit()
    client = full_app.test_client()
    assert sign_in(client, email).status_code == 200
    return client


class TestLibrarySize:
    def test_the_full_library_is_loaded_for_these_tests(self, perf_client):
        total = perf_client.get("/api/v1/foods?per_page=1").get_json()["data"]["pagination"]["total"]
        assert total >= 200, f"only {total} foods - performance numbers would be meaningless"


class TestSearchPerformance:
    @pytest.mark.parametrize("term", ["", "a", "dal", "rice", "chicken", "paneer", "zzzznotfound"])
    def test_search_stays_inside_its_budget(self, perf_client, term):
        elapsed, response = timed(lambda: perf_client.get(f"/api/v1/foods?q={term}"))
        assert response.status_code == 200
        assert elapsed < SEARCH_BUDGET_MS, f"search for {term!r} took {elapsed:.0f} ms"

    def test_a_single_letter_query_is_not_pathological(self, perf_client):
        """The widest possible match must not be dramatically slower than a narrow one."""
        broad, _ = timed(lambda: perf_client.get("/api/v1/foods?q=a&per_page=50"))
        narrow, _ = timed(lambda: perf_client.get("/api/v1/foods?q=paneer&per_page=50"))
        assert broad < SEARCH_BUDGET_MS
        assert broad < max(narrow * 12, 150), f"broad {broad:.0f} ms vs narrow {narrow:.0f} ms"

    def test_search_uses_a_bounded_number_of_queries(self, full_app, perf_client):
        with full_app.app_context():
            engine = db.engine
        with QueryCounter(engine) as counter:
            perf_client.get("/api/v1/foods?q=dal&per_page=20")
        # One count, one page of results, plus the session lookup for the user.
        assert counter.count <= 4, counter.statements

    def test_page_size_does_not_change_the_query_count(self, full_app, perf_client):
        with full_app.app_context():
            engine = db.engine
        counts = []
        for per_page in (1, 10, 50):
            with QueryCounter(engine) as counter:
                perf_client.get(f"/api/v1/foods?per_page={per_page}")
            counts.append(counter.count)
        assert len(set(counts)) == 1, counts

    def test_walking_every_page_of_the_library_is_quick(self, perf_client):
        start = time.perf_counter()
        page, seen = 1, 0
        while True:
            data = perf_client.get(f"/api/v1/foods?per_page=50&page={page}").get_json()["data"]
            seen += len(data["items"])
            if not data["pagination"]["has_next"]:
                break
            page += 1
        elapsed = (time.perf_counter() - start) * 1000
        assert seen >= 200
        assert elapsed < 3000, f"walking the library took {elapsed:.0f} ms"


class TestDashboardPerformance:
    def test_an_empty_dashboard_is_fast(self, perf_client):
        elapsed, response = timed(lambda: perf_client.get("/api/v1/dashboard"))
        assert response.status_code == 200
        assert elapsed < DASHBOARD_BUDGET_MS, f"{elapsed:.0f} ms"

    def test_a_busy_dashboard_is_still_fast(self, busy_client):
        elapsed, response = timed(lambda: busy_client.get("/api/v1/dashboard"))
        assert response.status_code == 200
        assert response.get_json()["data"]["entry_count"] == 12
        assert elapsed < DASHBOARD_BUDGET_MS, f"{elapsed:.0f} ms"

    def test_the_dashboard_does_not_issue_one_query_per_entry(self, full_app, busy_client):
        """The N+1 guard: 12 entries must not mean 12 extra queries."""
        with full_app.app_context():
            engine = db.engine
        with QueryCounter(engine) as counter:
            response = busy_client.get("/api/v1/dashboard")
        assert response.get_json()["data"]["entry_count"] == 12
        assert counter.count <= 8, f"{counter.count} queries for 12 entries:\n" + "\n".join(
            counter.statements
        )

    def test_the_dashboard_page_renders_inside_its_budget(self, busy_client):
        elapsed, response = timed(lambda: busy_client.get("/dashboard"), repeats=3)
        assert response.status_code == 200
        assert elapsed < PAGE_BUDGET_MS, f"{elapsed:.0f} ms"


class TestHistoryPerformance:
    def test_seven_days_of_history_is_fast(self, busy_client):
        elapsed, response = timed(lambda: busy_client.get("/api/v1/history?days=7"))
        assert response.status_code == 200
        assert elapsed < HISTORY_BUDGET_MS, f"{elapsed:.0f} ms"

    def test_thirty_days_of_history_is_still_acceptable(self, busy_client):
        elapsed, response = timed(lambda: busy_client.get("/api/v1/history?days=30"), repeats=3)
        assert response.status_code == 200
        assert response.get_json()["data"]["summary"]["days_logged"] == 30
        assert elapsed < HISTORY_BUDGET_MS, f"{elapsed:.0f} ms"

    def test_history_does_not_issue_one_query_per_day(self, full_app, busy_client):
        with full_app.app_context():
            engine = db.engine
        with QueryCounter(engine) as counter:
            busy_client.get("/api/v1/history?days=30")
        assert counter.count <= 8, f"{counter.count} queries for 30 days:\n" + "\n".join(
            counter.statements
        )

    def test_widening_the_window_does_not_multiply_queries(self, full_app, busy_client):
        with full_app.app_context():
            engine = db.engine
        counts = []
        for days in (7, 30, 90):
            with QueryCounter(engine) as counter:
                busy_client.get(f"/api/v1/history?days={days}")
            counts.append(counter.count)
        assert max(counts) - min(counts) <= 1, counts

    def test_the_history_page_renders_inside_its_budget(self, busy_client):
        elapsed, response = timed(lambda: busy_client.get("/history"), repeats=3)
        assert response.status_code == 200
        assert elapsed < PAGE_BUDGET_MS, f"{elapsed:.0f} ms"


class TestWritePerformance:
    def test_logging_an_entry_is_fast(self, full_app, perf_client):
        from sqlalchemy import select

        from app.models import Food

        with full_app.app_context():
            food_id = db.session.scalar(select(Food.id).where(Food.owner_id.is_(None)).limit(1))

        durations = []
        for _ in range(10):
            start = time.perf_counter()
            response = perf_client.post(
                "/api/v1/entries",
                json={"food_id": food_id, "meal_type": "snack", "quantity": 1,
                      "unit": "serving", "log_date": date.today().isoformat()},
            )
            durations.append((time.perf_counter() - start) * 1000)
            assert response.status_code == 201
        median = statistics.median(durations)
        assert median < 400, f"median write took {median:.0f} ms"

    def test_write_time_does_not_grow_with_the_number_of_existing_entries(self, full_app, perf_client):
        from sqlalchemy import select

        from app.models import Food

        with full_app.app_context():
            food_id = db.session.scalar(select(Food.id).where(Food.owner_id.is_(None)).limit(1))

        def write():
            return perf_client.post(
                "/api/v1/entries",
                json={"food_id": food_id, "meal_type": "snack", "quantity": 1,
                      "unit": "serving", "log_date": (date.today() - timedelta(days=40)).isoformat()},
            )

        first_five = statistics.median([timed(write, repeats=1)[0] for _ in range(5)])
        last_five = statistics.median([timed(write, repeats=1)[0] for _ in range(5)])
        assert last_five < max(first_five * 5, 400), f"{first_five:.0f} ms -> {last_five:.0f} ms"


class TestCalculationPerformance:
    """The pure functions must be cheap enough to call per entry, per request."""

    def test_scoring_a_meal_is_sub_millisecond(self):
        from app.core.scoring import meal_balance_score

        totals = {
            "calories": 520.0, "carbs_g": 62.0, "protein_g": 25.0, "fat_g": 17.0,
            "sugar_g": 8.0, "fiber_g": 7.5, "sodium_mg": 400.0,
        }
        start = time.perf_counter()
        for _ in range(2000):
            meal_balance_score(totals)
        per_call = (time.perf_counter() - start) * 1000 / 2000
        assert per_call < 1.0, f"{per_call:.3f} ms per call"

    def test_scaling_a_portion_is_sub_millisecond(self):
        from app.core.nutrition import scale_per_100g

        per_100g = {
            "calories": 262.7, "carbs_g": 56.6, "protein_g": 7.9, "fat_g": 3.6,
            "sugar_g": 1.4, "fiber_g": 8.5, "sodium_mg": 243.8,
        }
        start = time.perf_counter()
        for _ in range(10000):
            scale_per_100g(per_100g, 137.5)
        per_call = (time.perf_counter() - start) * 1000 / 10000
        assert per_call < 0.2, f"{per_call:.4f} ms per call"

    def test_building_a_ninety_day_series_is_fast(self):
        from app.core.history import build_series, summarise_series
        from app.core.nutrition import zero_totals

        totals_by_date = {
            date.today() - timedelta(days=offset): dict(zero_totals(), calories=2000.0, carbs_g=200.0)
            for offset in range(90)
        }
        start = time.perf_counter()
        for _ in range(50):
            series = build_series(totals_by_date, date.today(), 90, carb_target_g=250)
            summarise_series(series)
        per_call = (time.perf_counter() - start) * 1000 / 50
        assert per_call < 25, f"{per_call:.2f} ms per call"


class TestConcurrentReads:
    def test_many_sequential_requests_stay_stable(self, busy_client):
        """A crude load check: 60 requests in a row, no degradation, no errors."""
        durations = []
        for _ in range(60):
            start = time.perf_counter()
            response = busy_client.get("/api/v1/dashboard")
            durations.append((time.perf_counter() - start) * 1000)
            assert response.status_code == 200
        first_ten = statistics.median(durations[:10])
        last_ten = statistics.median(durations[-10:])
        assert last_ten < max(first_ten * 3, 300), f"{first_ten:.0f} ms -> {last_ten:.0f} ms"
