"""Handler smoke tests — create AgentJobs without Telegram network."""

from __future__ import annotations

import uuid

from django.test import TestCase

from agents.models import AgentJob, TelegramEvent
from agents.telegram import handlers


class HandlerTests(TestCase):
    USER = 424242
    CHAT = 424242

    def test_start_help(self):
        r = handlers.handle_start(self.USER, self.CHAT, "")
        self.assertIn("Olife1 Crew online", r.reply)
        r2 = handlers.handle_help(self.USER, self.CHAT, "")
        self.assertIn("/plan", r2.reply)

    def test_plan_creates_job(self):
        r = handlers.handle_plan(self.USER, self.CHAT, "Add a test page")
        self.assertIsNotNone(r.job_id)
        job = AgentJob.objects.get(pk=r.job_id)
        self.assertEqual(job.agent_name, "orchestrator")
        self.assertTrue(job.command.startswith("plan:"))
        self.assertEqual(job.status, AgentJob.Status.PENDING)
        self.assertEqual(job.created_by, f"telegram:{self.USER}")
        self.assertEqual(job.telegram_chat_id, self.CHAT)

    def test_deploy_requires_confirm(self):
        r = handlers.handle_deploy(self.USER, self.CHAT, "26")
        self.assertIsNotNone(r.job_id)
        job = AgentJob.objects.get(pk=r.job_id)
        self.assertEqual(job.status, AgentJob.Status.PENDING_CONFIRM)
        self.assertIn("/confirm", r.reply)

    def test_confirm_promotes_to_pending(self):
        r = handlers.handle_rollback(self.USER, self.CHAT, "24")
        job_id = r.job_id
        c = handlers.handle_confirm(self.USER, self.CHAT, str(job_id))
        job = AgentJob.objects.get(pk=job_id)
        self.assertEqual(job.status, AgentJob.Status.PENDING)
        self.assertIn("Confirmed", c.reply)

    def test_cancel(self):
        r = handlers.handle_plan(self.USER, self.CHAT, "x")
        c = handlers.handle_cancel(self.USER, self.CHAT, str(r.job_id))
        job = AgentJob.objects.get(pk=r.job_id)
        self.assertEqual(job.status, AgentJob.Status.CANCELLED)
        self.assertIn("Cancelled", c.reply)

    def test_status_and_jobs(self):
        r = handlers.handle_plan(self.USER, self.CHAT, "status probe")
        s = handlers.handle_status(self.USER, self.CHAT, str(r.job_id))
        self.assertIn("PENDING", s.reply)
        TelegramEvent.objects.create(
            telegram_user_id=self.USER,
            command="/plan status probe",
            status=TelegramEvent.Status.HANDLED,
            job_uuid=r.job_id,
            reply_summary="Plan queued",
        )
        j = handlers.handle_jobs(self.USER, self.CHAT, "")
        self.assertIn("Last commands", j.reply)
        self.assertIn("HANDLED", j.reply)

    def test_unknown_dispatch(self):
        r = handlers.dispatch("/nope", self.USER, self.CHAT, "")
        self.assertIn("Unknown command", r.reply)

    def test_approve(self):
        target = uuid.uuid4()
        r = handlers.handle_approve(self.USER, self.CHAT, str(target))
        job = AgentJob.objects.get(pk=r.job_id)
        self.assertIn(str(target), job.command)
