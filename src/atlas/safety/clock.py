"""Clock abstraction for deterministic time-dependent safety testing."""

from __future__ import annotations

import time
from typing import Protocol


class Clock(Protocol):
    """Protocol for time sources."""

    def now(self) -> float:
        """Return current timestamp in seconds."""
        ...


class SystemClock:
    """Default clock backed by the system monotonic clock."""

    def now(self) -> float:
        return time.monotonic()


class ManualClock:
    """Scriptable clock for tests allowing exact control over elapsed time."""

    def __init__(self, initial_time: float = 0.0) -> None:
        self._current_time = initial_time

    def now(self) -> float:
        return self._current_time

    def advance(self, seconds: float) -> None:
        """Advance time forward by *seconds*."""
        self._current_time += seconds

    def set_time(self, t: float) -> None:
        """Set absolute current time."""
        self._current_time = t
