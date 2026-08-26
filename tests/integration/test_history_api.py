"""Integration tests for the seven-day history endpoint and progress page."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

pytestmark = pytest.mark.integration


def history(client, **params):
    query = "&".join(f"{key}={value}" for key, value in params.items())
    response = client.get(f"/api/v1/history?{query}" if query else "/api/v1/history")
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()["data"]


class TestWindowShape:
    def test_the_default_window_is_seven_days_ending_today(self, auth_client):
        data = history(auth_client)
        assert data["days"] == 7
        assert len(data["series"]) == 7
        assert data["end_date"] == date.today().isoformat()
        assert data["start_date"] == (date.today() - timedelta(days=6)).isoformat()

    def test_the_series_is_oldest_first_and_contiguous(self, auth_client):
        dates = [entry["date"] for entry in history(auth_client)["series"]]
        assert dates == sorted(dates)
        parsed = [date.fromisoformat(value) for value in dates]
        for earlier, later in zip(parsed, parsed[1:]):
            assert later - earlier == timedelta(days=1)

    @pytest.mark.parametrize("days", [1, 7, 14, 30, 90])
    def test_the_window_size_can_be_changed(self, auth_client, days):
        assert len(history(auth_client, days=days)["series"]) == days

    @pytest.mark.negative
    @pytest.mark.parametrize("days", [0, -1, 91, 1000, "abc"])
    def test_an_invalid_window_size_is_rejected(self, auth_client, days):
        response = auth_client.get(f"/api/v1/history?days={days}")
        assert response.status_code == 400
        assert response.get_json()["error"]["code"] == "invalid_days"

    def test_the_window_end_can_be_moved(self, auth_client):
        end = (date.today() - timedelta(days=10)).isoformat()
        data = history(auth_client, end=end)
        assert data["end_date"] == end

    @pytest.mark.negative
    def test_a_malformed_end_date_is_rejected(self, auth_client):
        assert auth_client.get("/api/v1/history?end=10-08-2026").status_code == 400


class TestEmptyHistory:
    def test_every_day_is_unlogged_with_zero_totals(self, auth_client):
        data = history(auth_client)
        assert all(entry["logged"] is False for entry in data["series"])
        assert all(entry["totals"]["calories"] == 0.0 for entry in data["series"])

    def test_the_summary_says_there_is_no_data(self, auth_client):
        summary = history(auth_client)["summary"]
        assert summary["has_data"] is False
        assert summary["days_logged"] == 0
        assert summary["days_within_carb_budget"] == 0

    def test_unlogged_days_have_no_balance_score(self, auth_client):
        assert all(entry["balance_score"] is None for entry in history(auth_client)["series"])


class TestPopulatedHistory:
    @pytest.fixture
    def week(self, auth_client, foods, logger):
        # Log on three of the last seven days, deliberately leaving gaps.
        logger(foods["Rice, cooked, plain"], meal="lunch", quantity=1, day=date.today())
        logger(foods["Chapati / roti (whole wheat)"], meal="dinner", quantity=2,
               day=date.today() - timedelta(days=2))
        logger(foods["Idli, steamed"], meal="breakfast", quantity=2,
               day=date.today() - timedelta(days=5))
        return history(auth_client)

    def test_only_the_logged_days_are_marked_logged(self, week):
        logged = [entry["date"] for entry in week["series"] if entry["logged"]]
        assert len(logged) == 3

    def test_gaps_keep_their_place_in_the_series(self, week):
        assert len(week["series"]) == 7
        flags = [entry["logged"] for entry in week["series"]]
        assert flags == [False, True, False, False, True, False, True]

    def test_the_summary_counts_logged_days(self, week):
        assert week["summary"]["days_logged"] == 3
        assert week["summary"]["days_in_window"] == 7
        assert week["summary"]["has_data"] is True

    def test_averages_are_over_logged_days_only(self, week):
        logged = [entry for entry in week["series"] if entry["logged"]]
        expected = sum(entry["totals"]["calories"] for entry in logged) / len(logged)
        assert week["summary"]["averages"]["calories"] == pytest.approx(expected, abs=0.2)

    def test_each_logged_day_carries_a_carb_percentage(self, week):
        for entry in week["series"]:
            if entry["logged"]:
                assert entry["carb_percent"] is not None
                assert entry["carb_status"] in {"comfortable", "on_track", "near_limit", "over_budget"}
            else:
                assert entry["carb_status"] is None

    def test_each_logged_day_carries_a_balance_score(self, week):
        for entry in week["series"]:
            if entry["logged"]:
                assert entry["balance_score"] is None or 0 <= entry["balance_score"] <= 100

    def test_the_goal_comparison_is_included(self, week):
        comparison = week["summary"]["goal_comparison"]
        assert comparison["carbs_g"]["goal"] == 200.0
        assert comparison["carbs_g"]["percent"] is not None

    def test_days_outside_the_window_are_excluded(self, auth_client, foods, logger):
        logger(foods["Paneer"], day=date.today() - timedelta(days=20))
        data = history(auth_client, days=7)
        assert data["summary"]["days_logged"] == 0

    def test_a_wider_window_picks_up_older_days(self, auth_client, foods, logger):
        logger(foods["Paneer"], day=date.today() - timedelta(days=20))
        assert history(auth_client, days=30)["summary"]["days_logged"] == 1

    def test_daily_totals_agree_with_the_dashboard_for_the_same_day(self, auth_client, week):
        for entry in week["series"]:
            if not entry["logged"]:
                continue
            day_payload = auth_client.get(
                f"/api/v1/dashboard?date={entry['date']}"
            ).get_json()["data"]
            for key, value in entry["totals"].items():
                assert value == pytest.approx(day_payload["totals"][key], abs=0.11)


class TestCarbBudgetCounting:
    def test_a_day_over_the_budget_is_not_counted_as_within(self, app, foods):
        from tests.conftest import _signed_in_client

        client = _signed_in_client(app, "history-over@example.test", goals={"carbs_g": 25})
        client.post(
            "/api/v1/entries",
            json={"food_id": foods["Rice, cooked, plain"], "meal_type": "lunch",
                  "quantity": 2, "unit": "serving", "log_date": date.today().isoformat()},
        )
        data = client.get("/api/v1/history").get_json()["data"]
        assert data["summary"]["days_logged"] == 1
        assert data["summary"]["days_within_carb_budget"] == 0

    def test_a_day_under_the_budget_is_counted(self, auth_client, foods, logger):
        logger(foods["Broccoli, raw"], quantity=1)
        data = history(auth_client)
        assert data["summary"]["days_within_carb_budget"] == 1


class TestHistoryPage:
    def test_the_page_renders_charts_and_a_matching_table(self, auth_client, logger, food_id):
        logger(food_id, quantity=2)
        body = auth_client.get("/history").get_data(as_text=True)
        assert 'data-chart="carbs"' in body
        assert 'data-chart="macros"' in body
        assert 'data-testid="history-table"' in body
        assert 'id="history-data"' in body  # the JSON the charts are drawn from

    def test_the_table_contains_a_row_for_every_day(self, auth_client, logger, food_id):
        logger(food_id)
        body = auth_client.get("/history").get_data(as_text=True)
        for offset in range(7):
            day = (date.today() - timedelta(days=offset)).isoformat()
            assert f'data-testid="history-row-{day}"' in body

    def test_the_page_shows_an_empty_state_when_nothing_is_logged(self, auth_client):
        body = auth_client.get("/history").get_data(as_text=True)
        assert 'data-testid="history-empty-state"' in body

    def test_the_window_size_selector_is_honoured(self, auth_client, logger, food_id):
        logger(food_id)
        body = auth_client.get("/history?days=14").get_data(as_text=True)
        assert "14-day progress" in body

    def test_an_out_of_range_window_is_clamped_rather_than_failing(self, auth_client):
        assert auth_client.get("/history?days=500").status_code == 200
        assert auth_client.get("/history?days=-3").status_code == 200

    def test_the_page_requires_a_session(self, client):
        assert client.get("/history").status_code == 302
