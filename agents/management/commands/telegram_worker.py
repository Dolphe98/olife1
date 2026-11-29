"""Long-running Telegram bot worker — Phase 5."""

from __future__ import annotations

import os

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        "Run the Olife Telegram control bot (polling). "
        "Exits gracefully if TELEGRAM_BOT_TOKEN is unset."
    )

    def handle(self, *args, **options):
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
