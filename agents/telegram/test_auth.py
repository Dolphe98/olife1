"""Unit tests for Telegram auth + rate limit (stdlib unittest)."""

from __future__ import annotations

import os
import unittest
from unittest import mock

from agents.telegram.auth import RateLimiter, is_authorized


class AuthTests(unittest.TestCase):
    def test_is_authorized_whitelisted(self):
        with mock.patch.dict(
            os.environ, {"TELEGRAM_ALLOWED_IDS": "111,222"}, clear=False
        ):
            os.environ.pop("TELEGRAM_ALLOWED_CHAT_IDS", None)
            self.assertTrue(is_authorized(111))
            self.assertTrue(is_authorized(222))

    def test_is_authorized_not_whitelisted(self):
        with mock.patch.dict(
            os.environ, {"TELEGRAM_ALLOWED_IDS": "111"}, clear=False
        ):
            os.environ.pop("TELEGRAM_ALLOWED_CHAT_IDS", None)
            self.assertFalse(is_authorized(999))

    def test_fallback_chat_ids_env(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("TELEGRAM_")}
        env["TELEGRAM_ALLOWED_CHAT_IDS"] = "555"
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertTrue(is_authorized(555))
            self.assertFalse(is_authorized(1))

    def test_rate_limit_under(self):
        lim = RateLimiter(max_per_minute=10)
        now = 1_000_000.0
        for i in range(10):
            self.assertTrue(lim.check(42, now=now + i * 0.01), msg=f"hit {i}")

    def test_rate_limit_over(self):
        lim = RateLimiter(max_per_minute=10)
        now = 2_000_000.0
        for _ in range(10):
            self.assertTrue(lim.check(7, now=now))
        self.assertFalse(lim.check(7, now=now))

    def test_rate_limit_reset(self):
        lim = RateLimiter(max_per_minute=10)
        now = 3_000_000.0
        for _ in range(10):
            lim.check(9, now=now)
        self.assertFalse(lim.check(9, now=now))
        # After window elapses, allowed again
        self.assertTrue(lim.check(9, now=now + 61))


if __name__ == "__main__":
    unittest.main()
