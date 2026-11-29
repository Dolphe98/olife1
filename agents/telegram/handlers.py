"""Per-command Telegram handlers — create/query AgentJobs only (no shell)."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Callable

from django.utils import timezone

from agents.models import AgentJob
from agents.telegram import format as fmt

logger = logging.getLogger(__name__)


@dataclass
class HandlerResult:
    reply: str
    job_id: uuid.UUID | None = None


def _created_by(user_id: int) -> str:
    return f"telegram:{int(user_id)}"


def _safe(fn: Callable[[], HandlerResult]) -> HandlerResult:
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 — never raise to Telegram loop
        logger.exception("telegram handler error")
        return HandlerResult(reply=f"Error: {type(exc).__name__}")


def handle_start(_user_id: int, _chat_id: int, _args: str) -> HandlerResult:
    return HandlerResult(reply=fmt.start_help_text(extended=False))


def handle_help(_user_id: int, _chat_id: int, _args: str) -> HandlerResult:
    return HandlerResult(reply=fmt.start_help_text(extended=True))


def handle_plan(user_id: int, chat_id: int, args: str) -> HandlerResult:
    def run() -> HandlerResult:
        task = (args or "").strip()
        if not task:
            return HandlerResult(reply="Usage: /plan <task>")
        job = AgentJob.objects.create(
            agent_name="orchestrator",
            command=f"plan: {task}",
            status=AgentJob.Status.PENDING,
            created_by=_created_by(user_id),
            telegram_chat_id=chat_id,
        )
        return HandlerResult(
            reply=f"Plan queued. Job `{job.id}`",
            job_id=job.id,
        )

    return _safe(run)


def handle_approve(user_id: int, chat_id: int, args: str) -> HandlerResult:
    def run() -> HandlerResult:
        raw = (args or "").strip()
        if not raw:
            return HandlerResult(reply="Usage: /approve <job_uuid>")
        try:
            target = uuid.UUID(raw.split()[0])
        except ValueError:
            return HandlerResult(reply="Invalid job UUID.")
        job = AgentJob.objects.create(
            agent_name="orchestrator",
            command=f"approve: {target}",
            status=AgentJob.Status.PENDING,
            created_by=_created_by(user_id),
            telegram_chat_id=chat_id,
        )
        return HandlerResult(
            reply=f"Approve queued. Job `{job.id}`",
            job_id=job.id,
        )

    return _safe(run)


def _pending_confirm(
    *,
    user_id: int,
    chat_id: int,
    agent_command: str,
    label: str,
) -> HandlerResult:
    job = AgentJob.objects.create(
        agent_name="deployer",
        command=agent_command,
        status=AgentJob.Status.PENDING_CONFIRM,
        created_by=_created_by(user_id),
        telegram_chat_id=chat_id,
    )
    return HandlerResult(
        reply=(
            f"{label} pending confirm. Job `{job.id}`\n"
            f"Reply `/confirm {job.id}` to proceed (expires in 5 min)."
        ),
        job_id=job.id,
    )


def handle_deploy(user_id: int, chat_id: int, args: str) -> HandlerResult:
    def run() -> HandlerResult:
        raw = (args or "").strip()
        if not raw.isdigit():
            return HandlerResult(reply="Usage: /deploy <PR_number>")
        return _pending_confirm(
            user_id=user_id,
            chat_id=chat_id,
            agent_command=f"deploy: {raw}",
            label=f"Deploy PR #{raw}",
        )

    return _safe(run)


def handle_rollback(user_id: int, chat_id: int, args: str) -> HandlerResult:
    def run() -> HandlerResult:
        raw = (args or "").strip()
        if not raw.isdigit():
            return HandlerResult(reply="Usage: /rollback <PR_number>")
        return _pending_confirm(
            user_id=user_id,
            chat_id=chat_id,
            agent_command=f"rollback: {raw}",
            label=f"Rollback PR #{raw}",
        )

    return _safe(run)


def handle_status(user_id: int, chat_id: int, args: str) -> HandlerResult:
    def run() -> HandlerResult:
        raw = (args or "").strip()
        if not raw:
            return HandlerResult(reply="Usage: /status <job_uuid>")
        try:
            job_id = uuid.UUID(raw.split()[0])
        except ValueError:
            return HandlerResult(reply="Invalid job UUID.")
        job = AgentJob.objects.filter(pk=job_id).first()
        if job is None:
            return HandlerResult(reply="Job not found.")
        return HandlerResult(reply=fmt.format_job_status(job))

    return _safe(run)


def handle_jobs(user_id: int, chat_id: int, _args: str) -> HandlerResult:
    def run() -> HandlerResult:
        jobs = list(
            AgentJob.objects.filter(created_by=_created_by(user_id)).order_by(
                "-created_at"
            )[:5]
        )
        return HandlerResult(reply=fmt.format_jobs_list(jobs))

    return _safe(run)


def handle_health(_user_id: int, _chat_id: int, _args: str) -> HandlerResult:
    def run() -> HandlerResult:
        from crm.queries import system_health

        health = system_health()
        return HandlerResult(reply=fmt.format_health(health))

    return _safe(run)


def handle_confirm(user_id: int, chat_id: int, args: str) -> HandlerResult:
    def run() -> HandlerResult:
        raw = (args or "").strip()
        if not raw:
            return HandlerResult(reply="Usage: /confirm <job_uuid>")
        try:
            job_id = uuid.UUID(raw.split()[0])
        except ValueError:
            return HandlerResult(reply="Invalid job UUID.")
        job = AgentJob.objects.filter(pk=job_id).first()
        if job is None:
            return HandlerResult(reply="Job not found.")
        if job.created_by != _created_by(user_id):
            return HandlerResult(reply="Job not found.")
        if job.status != AgentJob.Status.PENDING_CONFIRM:
            return HandlerResult(reply=f"Job is {job.status}, not awaiting confirm.")
        age = timezone.now() - job.created_at
        if age.total_seconds() > 300:
            job.status = AgentJob.Status.CANCELLED
            job.error = "confirm window expired (5 min)"
            job.finished_at = timezone.now()
            job.save(update_fields=["status", "error", "finished_at"])
            return HandlerResult(reply="Confirm window expired; job cancelled.")
        job.status = AgentJob.Status.PENDING
        job.save(update_fields=["status"])
        return HandlerResult(
            reply=f"Confirmed. Job `{job.id}` now PENDING for worker.",
            job_id=job.id,
        )

    return _safe(run)


def handle_cancel(user_id: int, chat_id: int, args: str) -> HandlerResult:
    def run() -> HandlerResult:
        raw = (args or "").strip()
        if not raw:
            return HandlerResult(reply="Usage: /cancel <job_uuid>")
        try:
            job_id = uuid.UUID(raw.split()[0])
        except ValueError:
            return HandlerResult(reply="Invalid job UUID.")
        job = AgentJob.objects.filter(pk=job_id).first()
        if job is None or job.created_by != _created_by(user_id):
            return HandlerResult(reply="Job not found.")
        if job.status not in (
            AgentJob.Status.PENDING,
            AgentJob.Status.PENDING_CONFIRM,
        ):
            return HandlerResult(reply=f"Cannot cancel job in status {job.status}.")
        job.status = AgentJob.Status.CANCELLED
        job.finished_at = timezone.now()
        job.error = "cancelled via Telegram"
        job.save(update_fields=["status", "finished_at", "error"])
        return HandlerResult(reply=f"Cancelled `{job.id}`.")

    return _safe(run)


COMMANDS: dict[str, Callable[[int, int, str], HandlerResult]] = {
    "/start": handle_start,
    "/help": handle_help,
    "/plan": handle_plan,
    "/approve": handle_approve,
    "/deploy": handle_deploy,
    "/rollback": handle_rollback,
    "/status": handle_status,
    "/jobs": handle_jobs,
    "/health": handle_health,
    "/confirm": handle_confirm,
    "/cancel": handle_cancel,
}


def dispatch(command: str, user_id: int, chat_id: int, args: str) -> HandlerResult:
    handler = COMMANDS.get(command)
    if handler is None:
        return HandlerResult(reply="Unknown command. Send /help.")
    return handler(user_id, chat_id, args)
