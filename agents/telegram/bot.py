"""Telegram long-poll listener + result poller (Phase 5)."""

from __future__ import annotations

import logging
import os
import signal
from datetime import datetime, timezone
from pathlib import Path

from asgiref.sync import sync_to_async
from django.conf import settings
from telegram import Update
from telegram.ext import Application, ContextTypes, MessageHandler, filters

from agents.models import TelegramEvent
from agents.telegram.auth import RateLimiter, allowed_id_count, is_authorized
from agents.telegram.handlers import HandlerResult, dispatch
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


def _create_event(
    *,
    user_id: int,
    username: str | None,
    command: str,
    status: str,
    reply_summary: str = "",
    job_uuid=None,
) -> TelegramEvent:
    return TelegramEvent.objects.create(
        telegram_user_id=user_id,
        telegram_username=username or None,
        command=command,
        status=status,
        reply_summary=reply_summary[:2000],
        job_uuid=job_uuid,
    )


def _finalize_event(
    event_id,
    *,
    status: str,
    reply_summary: str,
    job_uuid=None,
) -> None:
    TelegramEvent.objects.filter(pk=event_id).update(
        status=status,
        reply_summary=(reply_summary or "")[:2000],
        job_uuid=job_uuid,
    )


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    chat = update.effective_chat
    if message is None or user is None or chat is None:
        return

    user_id = int(user.id)
    chat_id = int(chat.id)
    username = (user.username or "")[:64] or None

    text = message.text or message.caption or ""
    cmd, args = _parse_message(text)
    cmd_line = f"{cmd} {args}".strip() if cmd else (text or "(empty)")[:80]

    if not is_authorized(user_id):
        logger.warning("telegram rejected: user=%s reason=auth", user_id)
        await sync_to_async(_create_event, thread_sensitive=True)(
            user_id=user_id,
            username=username,
            command=cmd_line,
            status=TelegramEvent.Status.REJECTED_AUTH,
            reply_summary="silent drop",
        )
        return

    if not _rate.check(user_id):
        logger.warning("telegram rejected: user=%s reason=rate", user_id)
        await sync_to_async(_create_event, thread_sensitive=True)(
            user_id=user_id,
            username=username,
            command=cmd_line,
            status=TelegramEvent.Status.REJECTED_RATE,
            reply_summary="Slow down.",
        )
        await message.reply_text("Slow down.")
        return

    logger.info("telegram received: user=%s cmd=%s", user_id, cmd_line[:80])

    if not cmd:
        event = await sync_to_async(_create_event, thread_sensitive=True)(
            user_id=user_id,
            username=username,
            command=cmd_line,
            status=TelegramEvent.Status.RECEIVED,
        )
        await message.reply_text("Unknown command. Send /help.")
        await sync_to_async(_finalize_event, thread_sensitive=True)(
            event.id,
            status=TelegramEvent.Status.HANDLED,
            reply_summary="Unknown command. Send /help.",
        )
        await sync_to_async(audit_command, thread_sensitive=True)(
            user_id, "(non-command)", None
        )
        return

    event = await sync_to_async(_create_event, thread_sensitive=True)(
        user_id=user_id,
        username=username,
        command=cmd_line,
        status=TelegramEvent.Status.RECEIVED,
    )

    # Single wrap point — keep handlers sync; matches poller.py pattern.
    result: HandlerResult = await sync_to_async(dispatch, thread_sensitive=True)(
        cmd, user_id, chat_id, args
    )

    final_status = (
        TelegramEvent.Status.ERROR
        if result.status_tag == "error"
        else TelegramEvent.Status.HANDLED
    )
    await sync_to_async(_finalize_event, thread_sensitive=True)(
        event.id,
        status=final_status,
        reply_summary=result.reply,
        job_uuid=result.job_id,
    )
    await sync_to_async(audit_command, thread_sensitive=True)(
        user_id,
        cmd_line,
        str(result.job_id) if result.job_id else None,
    )

    if result.status_tag == "error":
        logger.error(
            "telegram failed: user=%s err=%s",
            user_id,
            (result.reply or "")[:80],
        )
    else:
        logger.info(
            "telegram handled: user=%s job=%s status=%s",
            user_id,
            result.job_id or "none",
            result.status_tag,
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
