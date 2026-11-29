"""Telegram long-poll listener + result poller (Phase 5)."""

from __future__ import annotations

import logging
import os
import signal
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from telegram import Update
from telegram.ext import Application, ContextTypes, MessageHandler, filters

from agents.telegram.auth import RateLimiter, allowed_id_count, is_authorized
from agents.telegram.handlers import dispatch
from agents.telegram.poller import poll_once

logger = logging.getLogger(__name__)

_rate = RateLimiter(max_per_minute=10)


def _token_prefix() -> str:
    tok = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    if not tok:
        return "(missing)"
    return f"{tok[:8]}..."


def _audit_path() -> Path:
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = Path(settings.BASE_DIR) / "logs" / "audit" / f"telegram_{day}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def audit_command(user_id: int, command: str, job_uuid: str | None) -> None:
    ts = datetime.now(timezone.utc).isoformat()
    line = (
        f"- {ts} user_id={user_id} command={command!r} "
        f"job_uuid={job_uuid or '-'}\n"
    )
    path = _audit_path()
    if not path.exists():
        path.write_text(
            f"# Telegram command audit — {datetime.now(timezone.utc).date()}\n\n",
            encoding="utf-8",
        )
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line)


def _parse_message(text: str) -> tuple[str, str]:
    text = (text or "").strip()
    if not text.startswith("/"):
        return "", text
    parts = text.split(maxsplit=1)
    cmd = parts[0].split("@", 1)[0].lower()
    args = parts[1] if len(parts) > 1 else ""
    return cmd, args


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    chat = update.effective_chat
    if message is None or user is None or chat is None:
        return

    user_id = int(user.id)
    chat_id = int(chat.id)

    if not is_authorized(user_id):
        # Silent drop — do not confirm bot existence.
        logger.info("telegram drop unauthorized user_id=%s", user_id)
        return

    if not _rate.check(user_id):
        await message.reply_text("Slow down.")
        return

    text = message.text or message.caption or ""
    cmd, args = _parse_message(text)
    if not cmd:
        await message.reply_text("Unknown command. Send /help.")
        audit_command(user_id, "(non-command)", None)
        return

    result = dispatch(cmd, user_id, chat_id, args)
    audit_command(
        user_id,
        f"{cmd} {args}".strip(),
        str(result.job_id) if result.job_id else None,
    )
    try:
        await message.reply_text(result.reply, parse_mode="Markdown")
    except Exception:  # noqa: BLE001 — Markdown entity errors → plain text
        await message.reply_text(result.reply)


async def _poller_loop(application: Application) -> None:
    import asyncio

    async def send(chat_id: int, text: str) -> None:
        try:
            await application.bot.send_message(
                chat_id=chat_id, text=text, parse_mode="Markdown"
            )
        except Exception:  # noqa: BLE001
            await application.bot.send_message(chat_id=chat_id, text=text)

    while True:
        try:
            await poll_once(send)
        except Exception:  # noqa: BLE001
            logger.exception("telegram poller iteration failed")
        await asyncio.sleep(5)


async def _post_init(application: Application) -> None:
    import asyncio

    application.bot_data["poller_task"] = asyncio.create_task(
        _poller_loop(application)
    )
    n = allowed_id_count()
    logger.info(
        "Telegram bot polling, authorized %s chat IDs (token=%s)",
        n,
        _token_prefix(),
    )
    print(f"Telegram bot polling, authorized {n} chat IDs", flush=True)


def build_application(token: str) -> Application:
    app = (
        Application.builder()
        .token(token)
        .post_init(_post_init)
        .build()
    )
    app.add_handler(MessageHandler(filters.TEXT | filters.COMMAND, on_message))
    return app


def run_bot() -> None:
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    if not token:
        print("Telegram disabled, token missing", flush=True)
        return

    app = build_application(token)

    def _stop(*_args):
        logger.info("SIGTERM/SIGINT — stopping telegram bot")

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    # run_polling blocks until interrupted.
    app.run_polling(drop_pending_updates=True, close_loop=False)
