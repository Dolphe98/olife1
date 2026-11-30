"""Whitelist + rate limit for Telegram ingress (Phase 5)."""

from __future__ import annotations

import os
import time
from collections import defaultdict, deque


def _allowed_ids() -> set[int]:
    """
    Prefer TELEGRAM_ALLOWED_IDS; fall back to TELEGRAM_ALLOWED_CHAT_IDS
    (existing Railway / .env.example name).
    """
    raw = (
        os.environ.get("TELEGRAM_ALLOWED_IDS")
        or os.environ.get("TELEGRAM_ALLOWED_CHAT_IDS")
        or ""
    )
    out: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.add(int(part))
        except ValueError:
            continue
    return out


def is_authorized(user_id: int) -> bool:
    allowed = _allowed_ids()
    if not allowed:
        return False
    return int(user_id) in allowed


def allowed_id_count() -> int:
    return len(_allowed_ids())


class RateLimiter:
    """In-memory sliding window: max N commands per user per minute."""

    def __init__(self, max_per_minute: int = 10, window_seconds: float = 60.0):
        self.max_per_minute = max_per_minute
        self.window_seconds = window_seconds
        self._hits: dict[int, deque[float]] = defaultdict(deque)

    def check(self, user_id: int, now: float | None = None) -> bool:
        """Return True if allowed; False if over limit. Records a hit when allowed."""
        now = time.time() if now is None else now
        q = self._hits[int(user_id)]
        cutoff = now - self.window_seconds
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= self.max_per_minute:
            return False
        q.append(now)
        return True

    def reset(self, user_id: int | None = None) -> None:
        if user_id is None:
            self._hits.clear()
        else:
            self._hits.pop(int(user_id), None)
