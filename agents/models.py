import uuid

from django.db import models


class AgentJob(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PENDING_CONFIRM = "PENDING_CONFIRM", "Pending confirm"
        RUNNING = "RUNNING", "Running"
        PLANNED = "PLANNED", "Planned"
        SUCCEEDED = "SUCCEEDED", "Succeeded"
        FAILED = "FAILED", "Failed"
        CANCELLED = "CANCELLED", "Cancelled"

    class CreatedBy(models.TextChoices):
        CLI = "cli", "CLI"
        TELEGRAM = "telegram", "Telegram"
        ADMIN = "admin", "Admin"
        ORCHESTRATOR = "orchestrator", "Orchestrator"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    agent_name = models.CharField(max_length=64, db_index=True)
    command = models.TextField()
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    result = models.TextField(null=True, blank=True)
    error = models.TextField(null=True, blank=True)
    # Telegram uses "telegram:<user_id>" (widened in 0005); other sources use CreatedBy values.
    created_by = models.CharField(
        max_length=64,
        default=CreatedBy.CLI,
        db_index=True,
    )
    telegram_chat_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    notified_at = models.DateTimeField(null=True, blank=True, db_index=True)
    parent_job = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="child_jobs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    duration_ms = models.IntegerField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.agent_name} {self.status} ({self.id})"

    @property
    def telegram_user_id(self) -> int | None:
        if not (self.created_by or "").startswith("telegram:"):
            return None
        try:
            return int(self.created_by.split(":", 1)[1])
        except (IndexError, ValueError):
            return None
