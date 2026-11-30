"""State matrix for /cancel — PLANNED allowed; RUNNING/APPROVED not."""

from __future__ import annotations

from django.test import TestCase
from django.utils import timezone

from agents.models import AgentJob
from agents.telegram import handlers


USER = 515151
CHAT = 515151


def _job(*, status: str, command: str = "plan: cancel matrix") -> AgentJob:
    return AgentJob.objects.create(
        agent_name="orchestrator",
        command=command,
        status=status,
        created_by=f"telegram:{USER}",
        telegram_chat_id=CHAT,
    )


class CancelStatusMatrixTests(TestCase):
    def test_cancel_pending_succeeds(self):
        job = _job(status=AgentJob.Status.PENDING)
        r = handlers.handle_cancel(USER, CHAT, str(job.id))
        job.refresh_from_db()
        self.assertEqual(job.status, AgentJob.Status.CANCELLED)
        self.assertIn("Cancelled", r.reply)
        self.assertIn(str(job.id), r.reply)

    def test_cancel_pending_confirm_succeeds(self):
        job = _job(status=AgentJob.Status.PENDING_CONFIRM, command="deploy: 1")
        r = handlers.handle_cancel(USER, CHAT, str(job.id))
        job.refresh_from_db()
        self.assertEqual(job.status, AgentJob.Status.CANCELLED)
        self.assertIn("Cancelled", r.reply)

    def test_cancel_planned_succeeds(self):
        job = _job(status=AgentJob.Status.PLANNED)
        r = handlers.handle_cancel(USER, CHAT, str(job.id))
        job.refresh_from_db()
        self.assertEqual(job.status, AgentJob.Status.CANCELLED)
        self.assertEqual(job.error, "cancelled via Telegram")
        self.assertIsNotNone(job.finished_at)
        self.assertIn("Cancelled", r.reply)

    def test_cancel_running_refused_with_actionable_message(self):
        job = _job(status=AgentJob.Status.RUNNING)
        r = handlers.handle_cancel(USER, CHAT, str(job.id))
        job.refresh_from_db()
        self.assertEqual(job.status, AgentJob.Status.RUNNING)
        self.assertIn("RUNNING", r.reply)
        self.assertIn("/rollback", r.reply)

    def test_cancel_approved_refused(self):
        # Forward-compat string (not yet a TextChoices member).
        job = _job(status="APPROVED")
        r = handlers.handle_cancel(USER, CHAT, str(job.id))
        job.refresh_from_db()
        self.assertEqual(job.status, "APPROVED")
        self.assertIn("sub-agents already dispatched", r.reply)
        self.assertIn("/rollback", r.reply)

    def test_cancel_succeeded_refused(self):
        job = _job(status=AgentJob.Status.SUCCEEDED)
        r = handlers.handle_cancel(USER, CHAT, str(job.id))
        self.assertEqual(AgentJob.objects.get(pk=job.id).status, AgentJob.Status.SUCCEEDED)
        self.assertEqual(r.reply, "Job already SUCCEEDED. Nothing to cancel.")

    def test_cancel_failed_refused(self):
        job = _job(status=AgentJob.Status.FAILED)
        r = handlers.handle_cancel(USER, CHAT, str(job.id))
        self.assertEqual(r.reply, "Job already FAILED. Nothing to cancel.")

    def test_cancel_cancelled_refused(self):
        job = _job(status=AgentJob.Status.CANCELLED)
        job.finished_at = timezone.now()
        job.save(update_fields=["finished_at"])
        r = handlers.handle_cancel(USER, CHAT, str(job.id))
        self.assertEqual(r.reply, "Job already CANCELLED. Nothing to cancel.")

    def test_cancel_partial_refused(self):
        job = _job(status="PARTIAL")
        r = handlers.handle_cancel(USER, CHAT, str(job.id))
        self.assertEqual(job.status, "PARTIAL")
        self.assertEqual(r.reply, "Job already PARTIAL. Nothing to cancel.")
