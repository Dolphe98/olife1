from django.contrib import admin

from .models import AgentJob, TelegramEvent


@admin.register(AgentJob)
class AgentJobAdmin(admin.ModelAdmin):
    list_display = ("id", "agent_name", "status", "created_by", "created_at", "duration_ms")
    list_filter = ("status", "agent_name", "created_by")
    search_fields = ("id", "agent_name", "command")
    readonly_fields = ("id", "created_at", "started_at", "finished_at", "duration_ms")


@admin.register(TelegramEvent)
class TelegramEventAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "created_at",
        "telegram_user_id",
        "telegram_username",
        "status",
        "command",
        "job_uuid",
    )
    list_filter = ("status",)
    search_fields = ("command", "telegram_username", "job_uuid")
    readonly_fields = ("id", "created_at")
