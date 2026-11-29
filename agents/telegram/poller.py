"""Background delivery + PENDING_CONFIRM expiry for Telegram jobs."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Awaitable, Callable

from asgiref.sync import sync_to_async
from django.utils import timezone

from agents.models import AgentJob
from agents.telegram import format as fmt

logger = logging.getLogger(__name__)

NOTIFY_STATUSES = (
    AgentJob.Status.SUCCEEDED,
    AgentJob.Status.FAILED,
    AgentJob.Status.PLANNED,
)

SendFn = Callable[[int, str], Awaitable[None]]


@sync_to_async
def _expire_stale_confirms() -> int:
    cutoff = timezone.now() - timedelta(minutes=5)
    qs = AgentJob.objects.filter(
        status=AgentJob.Status.PENDING_CONFIRM,
        created_at__lt=cutoff,
    )
    n = 0
    for job in qs.iterator():
        job.status = AgentJob.Status.CANCELLED
        job.error = "auto-cancelled: confirm not received within 5 min"
        job.finished_at = timezone.now()
        job.save(update_fields=["status", "error", "finished_at"])
        n += 1
    return n


@sync_to_async
def _jobs_to_notify():
    since = timezone.now() - timedelta(minutes=15)
    return list(
        AgentJob.objects.filter(
            created_by__startswith="telegram:",
            status__in=NOTIFY_STATUSES,
            notified_at__isnull=True,
            created_at__gte=since,
            telegram_chat_id__isnull=False,
        ).order_by("created_at")[:50]
    )


@sync_to_async
def _mark_notified(job_id) -> None:
    AgentJob.objects.filter(pk=job_id, notified_at__isnull=True).update(
        notified_at=timezone.now()
    )


async def poll_once(send: SendFn) -> None:
    expired = await _expire_stale_confirms()
    if expired:
        logger.info("telegram poller expired %s PENDING_CONFIRM jobs", expired)

    jobs = await _jobs_to_notify()
    for job in jobs:
        chat_id = job.telegram_chat_id
        if chat_id is None:
            continue
        text = fmt.format_job_status(job)
        try:
            try:
                await send(int(chat_id), text)
            except Exception:  # noqa: BLE001 — retry plain if Markdown fails
                # send() may use Markdown; callers should tolerate plain
                await send(int(chat_id), text.replace("*", "").replace("`", ""))
            await _mark_notified(job.id)
        except Exception:  # noqa: BLE001
            logger.exception("failed to notify chat for job %s", job.id)
