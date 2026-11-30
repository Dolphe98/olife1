"""Regression: Telegram dispatch must be safe under asyncio (PTB v21).

Production wraps `dispatch` with sync_to_async(thread_sensitive=True) in bot.py.
These tests exercise that same wrap so SynchronousOnlyOperation cannot return.
"""

from __future__ import annotations

import asyncio
import uuid

from asgiref.sync import sync_to_async
from django.core.exceptions import SynchronousOnlyOperation
from django.test import TestCase, TransactionTestCase

from agents.models import AgentJob
from agents.telegram import handlers


USER = 919191
CHAT = 919191


async def _dispatch_async(cmd: str, args: str = "") -> handlers.HandlerResult:
    """Mirror bot.py: await sync_to_async(dispatch, thread_sensitive=True)(...)."""
    return await sync_to_async(handlers.dispatch, thread_sensitive=True)(
        cmd, USER, CHAT, args
    )


def _run(cmd: str, args: str = "") -> handlers.HandlerResult:
    return asyncio.run(_dispatch_async(cmd, args))


class AsyncDispatchSafeTests(TransactionTestCase):
    """TransactionTestCase: asyncio.run + ORM needs real commits across threads."""

    def test_plan_creates_row_via_async_dispatch(self):
        r = _run("/plan", "Add a placeholder /hello/ page")
        self.assertEqual(r.status_tag, "ok")
        self.assertIsNotNone(r.job_id)
        self.assertIn("Plan queued", r.reply)
        self.assertFalse(r.reply.startswith("❌"))
        job = AgentJob.objects.get(pk=r.job_id)
        self.assertEqual(job.status, AgentJob.Status.PENDING)
        self.assertEqual(job.created_by, f"telegram:{USER}")

    def test_approve_creates_row(self):
        target = uuid.uuid4()
        r = _run("/approve", str(target))
        self.assertIsNotNone(r.job_id)
        self.assertTrue(AgentJob.objects.filter(pk=r.job_id).exists())

    def test_deploy_creates_pending_confirm(self):
        r = _run("/deploy", "42")
        self.assertIsNotNone(r.job_id)
        job = AgentJob.objects.get(pk=r.job_id)
        self.assertEqual(job.status, AgentJob.Status.PENDING_CONFIRM)

    def test_rollback_creates_pending_confirm(self):
        r = _run("/rollback", "7")
        self.assertIsNotNone(r.job_id)
        job = AgentJob.objects.get(pk=r.job_id)
        self.assertEqual(job.status, AgentJob.Status.PENDING_CONFIRM)

    def test_status_reads_job(self):
        created = _run("/plan", "status via async")
        r = _run("/status", str(created.job_id))
        self.assertIn("PENDING", r.reply)
        self.assertEqual(r.status_tag, "ok")

    def test_jobs_ok(self):
        r = _run("/jobs", "")
        self.assertEqual(r.status_tag, "ok")
        self.assertTrue(
            "Last commands" in r.reply or "No recent Telegram commands" in r.reply
        )

    def test_health_ok(self):
        r = _run("/health", "")
        self.assertEqual(r.status_tag, "ok")
        self.assertIn("System health", r.reply)

    def test_confirm_promotes(self):
        created = _run("/deploy", "99")
        r = _run("/confirm", str(created.job_id))
        job = AgentJob.objects.get(pk=created.job_id)
        self.assertEqual(job.status, AgentJob.Status.PENDING)
        self.assertIn("Confirmed", r.reply)

    def test_cancel_soft_cancels(self):
        created = _run("/plan", "cancel me")
        r = _run("/cancel", str(created.job_id))
        job = AgentJob.objects.get(pk=created.job_id)
        self.assertEqual(job.status, AgentJob.Status.CANCELLED)
        self.assertIn("Cancelled", r.reply)
        self.assertTrue(AgentJob.objects.filter(pk=created.job_id).exists())


class AsyncBugDocumentationTests(TestCase):
    def test_bare_orm_in_async_raises_without_wrap(self):
        """Documents the original bug: unwrapped ORM on the event loop fails."""

        async def bare_create():
            return AgentJob.objects.create(
                agent_name="orchestrator",
                command="plan: bare",
                status=AgentJob.Status.PENDING,
                created_by=f"telegram:{USER}",
                telegram_chat_id=CHAT,
            )

        with self.assertRaises(SynchronousOnlyOperation):
            asyncio.run(bare_create())

    def test_safe_failure_reply_is_explicit(self):
        """_safe must not return a 'queued'-shaped success string on ORM failure."""

        def boom():
            raise SynchronousOnlyOperation("fake")

        r = handlers._safe(boom)
        self.assertEqual(r.status_tag, "error")
        self.assertTrue(r.reply.startswith("❌"))
        self.assertIn("Nothing was created", r.reply)
        self.assertNotIn("Plan queued", r.reply)
