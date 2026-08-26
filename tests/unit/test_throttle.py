"""Unit tests for the login-throttle policy.

The policy is deliberately separated from the database and from the clock, so
"what happens exactly at the moment the lockout expires" can be tested without
sleeping and without flakiness.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.security import LoginThrottlePolicy

pytestmark = [pytest.mark.unit, pytest.mark.security]

NOW = datetime(2026, 8, 19, 12, 0, 0)


def ago(seconds: int) -> datetime:
    return NOW - timedelta(seconds=seconds)


@pytest.fixture
def policy():
    return LoginThrottlePolicy(max_attempts=5, window_seconds=900)


class TestPolicyConstruction:
    @pytest.mark.negative
    @pytest.mark.parametrize("max_attempts", [0, -1])
    def test_max_attempts_must_be_at_least_one(self, max_attempts):
        with pytest.raises(ValueError):
            LoginThrottlePolicy(max_attempts=max_attempts, window_seconds=900)

    @pytest.mark.negative
    @pytest.mark.parametrize("window", [0, -5])
    def test_window_must_be_positive(self, window):
        with pytest.raises(ValueError):
            LoginThrottlePolicy(max_attempts=5, window_seconds=window)


class TestAllowingAttempts:
    def test_no_history_allows(self, policy):
        decision = policy.evaluate([], NOW)
        assert decision.allowed is True
        assert decision.attempts_used == 0
        assert decision.attempts_remaining == 5

    def test_remaining_attempts_count_down(self, policy):
        for used in range(5):
            failures = [ago(60 * (index + 1)) for index in range(used)]
            decision = policy.evaluate(failures, NOW)
            assert decision.allowed is True
            assert decision.attempts_used == used
            assert decision.attempts_remaining == 5 - used

    @pytest.mark.boundary
    def test_the_attempt_at_the_limit_is_blocked(self, policy):
        failures = [ago(60 * (index + 1)) for index in range(5)]
        decision = policy.evaluate(failures, NOW)
        assert decision.allowed is False
        assert decision.attempts_remaining == 0

    @pytest.mark.boundary
    def test_one_attempt_below_the_limit_is_allowed(self, policy):
        failures = [ago(60 * (index + 1)) for index in range(4)]
        assert policy.evaluate(failures, NOW).allowed is True

    def test_more_failures_than_the_limit_stay_blocked(self, policy):
        failures = [ago(60 * (index + 1)) for index in range(20)]
        assert policy.evaluate(failures, NOW).allowed is False


class TestSlidingWindow:
    @pytest.mark.boundary
    def test_a_failure_exactly_at_the_window_edge_has_expired(self, policy):
        # The window is half-open: (now - 900s, now]. A failure 900 s old is out.
        failures = [ago(900)] + [ago(60 * (index + 1)) for index in range(4)]
        assert policy.evaluate(failures, NOW).allowed is True

    @pytest.mark.boundary
    def test_a_failure_one_second_inside_the_window_still_counts(self, policy):
        failures = [ago(899)] + [ago(60 * (index + 1)) for index in range(4)]
        assert policy.evaluate(failures, NOW).allowed is False

    def test_old_failures_are_excluded_from_the_count(self, policy):
        failures = [ago(5000), ago(4000), ago(3000), ago(2000), ago(1000)]
        decision = policy.evaluate(failures, NOW)
        assert decision.attempts_used == 0
        assert decision.allowed is True

    def test_recent_filter_returns_only_in_window_failures_sorted(self, policy):
        failures = [ago(10), ago(2000), ago(500), ago(1)]
        recent = policy.recent(failures, NOW)
        assert recent == [ago(500), ago(10), ago(1)]

    def test_lockout_expires_once_the_oldest_failure_ages_out(self, policy):
        failures = [ago(800) for _ in range(5)]
        assert policy.evaluate(failures, NOW).allowed is False
        # 101 seconds later the oldest failure is 901 s old and drops out.
        later = NOW + timedelta(seconds=101)
        assert policy.evaluate(failures, later).allowed is True


class TestRetryAfter:
    def test_retry_after_counts_down_to_the_unlock_moment(self, policy):
        failures = [ago(300) for _ in range(5)]
        decision = policy.evaluate(failures, NOW)
        # Oldest failure was 300 s ago, window is 900 s -> 600 s to wait.
        assert decision.retry_after_seconds == 600

    def test_retry_after_is_never_zero_while_blocked(self, policy):
        failures = [ago(899) for _ in range(5)]
        decision = policy.evaluate(failures, NOW)
        assert decision.allowed is False
        assert decision.retry_after_seconds >= 1

    def test_retry_after_is_zero_when_allowed(self, policy):
        assert policy.evaluate([], NOW).retry_after_seconds == 0

    def test_message_mentions_a_wait_in_minutes(self, policy):
        failures = [ago(60) for _ in range(5)]
        message = policy.evaluate(failures, NOW).message
        assert "minute" in message
        assert "Too many" in message

    def test_no_message_when_allowed(self, policy):
        assert policy.evaluate([], NOW).message == ""


class TestPolicyPurity:
    def test_the_failure_list_is_not_mutated(self, policy):
        failures = [ago(10), ago(20)]
        snapshot = list(failures)
        policy.evaluate(failures, NOW)
        assert failures == snapshot

    def test_evaluation_is_deterministic(self, policy):
        failures = [ago(index * 30) for index in range(1, 6)]
        first = policy.evaluate(failures, NOW)
        for _ in range(20):
            assert policy.evaluate(failures, NOW) == first

    @pytest.mark.equivalence
    @pytest.mark.parametrize(
        "max_attempts,failures_in_window,expected_allowed",
        [
            (1, 0, True),
            (1, 1, False),
            (3, 2, True),
            (3, 3, False),
            (10, 9, True),
            (10, 10, False),
        ],
    )
    def test_limits_of_different_sizes(self, max_attempts, failures_in_window, expected_allowed):
        policy = LoginThrottlePolicy(max_attempts=max_attempts, window_seconds=600)
        failures = [ago(index + 1) for index in range(failures_in_window)]
        assert policy.evaluate(failures, NOW).allowed is expected_allowed
