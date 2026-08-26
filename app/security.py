"""Security controls: response headers and login throttling.

The throttle is split in two on purpose:

  * :class:`LoginThrottlePolicy` is a pure decision function - given a list of
    failure timestamps and "now", it says whether to allow the attempt.  It has
    no database and no clock of its own, so it can be unit-tested exhaustively,
    including the exact boundary at which a lockout expires.
  * :class:`DatabaseLoginThrottle` supplies the timestamps from the
    ``login_attempts`` table and calls the policy.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Sequence

from flask import Flask, request
from sqlalchemy import delete, select

from .extensions import db
from .models import LoginAttempt


def register_security_headers(app: Flask) -> None:
    """Attach hardening headers to every response."""

    csp = app.config.get("CONTENT_SECURITY_POLICY")

    @app.after_request
    def _set_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), camera=(), microphone=()"
        )
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if csp:
            response.headers.setdefault("Content-Security-Policy", csp)
        if app.config.get("SESSION_COOKIE_SECURE"):
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        # Nothing in this application should be cached by a shared proxy.
        if request.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


@dataclass(frozen=True)
class ThrottleDecision:
    allowed: bool
    attempts_used: int
    attempts_remaining: int
    retry_after_seconds: int

    @property
    def message(self) -> str:
        if self.allowed:
            return ""
        minutes = max(1, (self.retry_after_seconds + 59) // 60)
        return (
            "Too many failed sign-in attempts for this account. "
            f"Try again in about {minutes} minute{'s' if minutes != 1 else ''}."
        )


class LoginThrottlePolicy:
    """Pure sliding-window failure policy."""

    def __init__(self, max_attempts: int, window_seconds: int) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if window_seconds < 1:
            raise ValueError("window_seconds must be at least 1")
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds

    def recent(self, failures: Sequence[datetime], now: datetime) -> List[datetime]:
        """Failures inside the sliding window, oldest first.

        A failure exactly ``window_seconds`` old has expired: the window is
        half-open, ``(now - window, now]``.
        """
        cutoff = now - timedelta(seconds=self.window_seconds)
        return sorted(stamp for stamp in failures if stamp > cutoff)

    def evaluate(self, failures: Sequence[datetime], now: datetime) -> ThrottleDecision:
        window = self.recent(failures, now)
        used = len(window)
        if used < self.max_attempts:
            return ThrottleDecision(
                allowed=True,
                attempts_used=used,
                attempts_remaining=self.max_attempts - used,
                retry_after_seconds=0,
            )
        oldest = window[0]
        unlock_at = oldest + timedelta(seconds=self.window_seconds)
        retry_after = max(1, int((unlock_at - now).total_seconds()))
        return ThrottleDecision(
            allowed=False,
            attempts_used=used,
            attempts_remaining=0,
            retry_after_seconds=retry_after,
        )


class DatabaseLoginThrottle:
    """Applies :class:`LoginThrottlePolicy` against the ``login_attempts`` table."""

    def __init__(self, policy: LoginThrottlePolicy, enabled: bool = True) -> None:
        self.policy = policy
        self.enabled = enabled

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def _failures(self, identifier: str) -> List[datetime]:
        cutoff = self._now() - timedelta(seconds=self.policy.window_seconds)
        rows = db.session.execute(
            select(LoginAttempt.attempted_at).where(
                LoginAttempt.identifier == identifier,
                LoginAttempt.attempted_at > cutoff,
            )
        ).scalars()
        return list(rows)

    def check(self, identifier: str) -> ThrottleDecision:
        if not self.enabled:
            return ThrottleDecision(True, 0, self.policy.max_attempts, 0)
        return self.policy.evaluate(self._failures(identifier), self._now())

    def record_failure(self, identifier: str, remote_addr: Optional[str] = None) -> None:
        if not self.enabled:
            return
        db.session.add(
            LoginAttempt(
                identifier=identifier, attempted_at=self._now(), remote_addr=remote_addr
            )
        )
        db.session.commit()

    def clear(self, identifier: str) -> None:
        """Called after a successful sign-in."""
        if not self.enabled:
            return
        db.session.execute(delete(LoginAttempt).where(LoginAttempt.identifier == identifier))
        db.session.commit()

    def purge_expired(self) -> int:
        cutoff = self._now() - timedelta(seconds=self.policy.window_seconds)
        result = db.session.execute(
            delete(LoginAttempt).where(LoginAttempt.attempted_at <= cutoff)
        )
        db.session.commit()
        return result.rowcount or 0


def build_throttle(app: Flask) -> DatabaseLoginThrottle:
    policy = LoginThrottlePolicy(
        max_attempts=int(app.config["LOGIN_MAX_ATTEMPTS"]),
        window_seconds=int(app.config["LOGIN_LOCKOUT_SECONDS"]),
    )
    return DatabaseLoginThrottle(policy, enabled=bool(app.config.get("LOGIN_THROTTLE_ENABLED", True)))
