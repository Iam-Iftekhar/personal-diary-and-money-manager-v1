"""Failure counters for sign-in and second-factor attempts.

In-process and therefore per-worker: the single-process deployment this phase
runs on is covered, and a multi-worker deployment would need the same interface
backed by Redis or Postgres. That limitation is recorded in the security note
rather than hidden.
"""

from __future__ import annotations

from collections import deque
from threading import Lock
from time import monotonic


class FailureLimiter:
    def __init__(self) -> None:
        self._failures: dict[str, deque[float]] = {}
        self._lock = Lock()

    def retry_after(self, key: str, limit: int, window_seconds: int) -> int | None:
        """Seconds to wait, or None when another attempt is allowed."""
        now = monotonic()
        with self._lock:
            recent = self._failures.get(key, ())
            hits = deque(moment for moment in recent if now - moment < window_seconds)
            if hits:
                self._failures[key] = hits
            else:
                self._failures.pop(key, None)
            if len(hits) < limit:
                return None
            return max(1, int(window_seconds - (now - hits[0])) + 1)

    def record_failure(self, key: str, window_seconds: int) -> None:
        now = monotonic()
        with self._lock:
            hits = self._failures.setdefault(key, deque())
            hits.append(now)
            while hits and now - hits[0] >= window_seconds:
                hits.popleft()

    def clear(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()


limiter = FailureLimiter()
