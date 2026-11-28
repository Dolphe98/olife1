import uuid

from django.db import models


class AgentJob(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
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
    created_by = models.CharField(
        max_length=16,
        choices=CreatedBy.choices,
        default=CreatedBy.CLI,
    )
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


class SiteAudit(models.Model):
    """Per-URL history row written by SiteAuditor (Phase 3B)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    url = models.URLField(max_length=500)
    status_per_check = models.JSONField(default=dict)
    response_times_ms = models.JSONField(default=dict)
    cert_days_remaining = models.IntegerField(null=True, blank=True)
    run_at = models.DateTimeField()
    job = models.ForeignKey(
        AgentJob,
        on_delete=models.CASCADE,
        related_name="site_audits",
    )

    class Meta:
        ordering = ["-run_at"]

    def __str__(self):
        return f"SiteAudit {self.url} @ {self.run_at}"


class ArchitectReport(models.Model):
    """Drift report history written by Architect (Phase 3C)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.CharField(max_length=128)
    commit_sha = models.CharField(max_length=64)
    run_at = models.DateTimeField()
    job = models.ForeignKey(
        AgentJob,
        on_delete=models.CASCADE,
        related_name="architect_reports",
    )
    summary_json = models.JSONField(default=dict)
    markdown = models.TextField()

    class Meta:
        ordering = ["-run_at"]

    def __str__(self):
        return f"ArchitectReport {self.branch}@{self.commit_sha[:7]} {self.run_at}"
