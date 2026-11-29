"""Long-running Telegram bot worker — Phase 5."""

from __future__ import annotations

import logging
import os
import sys

from django.core.management.base import BaseCommand

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Run the Olife Telegram control bot (polling). "
        "Exits gracefully if TELEGRAM_BOT_TOKEN is unset."
    )

    def handle(self, *args, **options):
        if os.environ.get("DJANGO_ALLOW_ASYNC_UNSAFE"):
            msg = (
                "DJANGO_ALLOW_ASYNC_UNSAFE is set. This silences "
                "SynchronousOnlyOperation — DO NOT use in production. "
                "Fix the async plumbing instead."
            )
            logger.error(msg)
            self.stderr.write(msg)
            sys.exit(1)

        token = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
        if not token:
            self.stdout.write("Telegram disabled, token missing")
            self.stdout.flush()
            return

        prefix = f"{token[:8]}..."
        self.stdout.write(f"TELEGRAM_BOT_TOKEN={prefix}")
        self.stdout.flush()

        from agents.telegram.bot import run_bot

        run_bot()
