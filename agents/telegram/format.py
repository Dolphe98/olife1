"""Format AgentJob / health payloads for Telegram (no secrets)."""

from __future__ import annotations

from typing import Any

from agents.models import AgentJob

# Hard deny substrings that look like secrets in outbound text.
_SECRET_MARKERS = (
    "TELEGRAM_BOT_TOKEN",
    "GEMINI_API_KEY",
    "GITHUB_TOKEN",
    "DATABASE_URL",
    "SECRET_KEY",
    "BEGIN PRIVATE KEY",
    "private_key",
    "service_role",
)


def scrub(text: str, limit: int = 3500) -> str:
    out = text or ""
    lower = out.lower()
    for marker in _SECRET_MARKERS:
        if marker.lower() in lower:
            out = "[redacted: possible secret content]"
            break
    if len(out) > limit:
        out = out[: limit - 20] + "\n…[truncated]"
    return out


def format_job_brief(job: AgentJob) -> str:
    short = str(job.id)[:8]
    return f"`{short}` {job.agent_name} {job.status}"


def format_job_status(job: AgentJob) -> str:
    dur = f"{job.duration_ms}ms" if job.duration_ms is not None else "—"
    line = (
        f"{job.agent_name} `{job.id}` → *{job.status}* · duration {dur}"
    )
    if job.status == AgentJob.Status.FAILED and job.error:
        line += f"\nError: {scrub(job.error, 500)}"
    elif job.result:
        line += f"\n{scrub(job.result, 1500)}"
    return line


def format_jobs_list(jobs: list[AgentJob]) -> str:
    if not jobs:
        return "No recent Telegram jobs."
    lines = [format_job_brief(j) for j in jobs]
    return "Last jobs:\n" + "\n".join(lines)


def format_telegram_events(events: list) -> str:
    """Format TelegramEvent rows for /jobs (owner history)."""
    if not events:
        return "No recent Telegram commands."
    lines = []
    for ev in events:
        short = str(ev.id)[:8]
        cmd = scrub(str(ev.command or ""), 60)
        job = f" job={str(ev.job_uuid)[:8]}" if ev.job_uuid else ""
        lines.append(f"`{short}` {ev.status} {cmd}{job}")
    return "Last commands:\n" + "\n".join(lines)


def format_health(health: dict[str, Any]) -> str:
    checks = health.get("checks") or {}
    order = (
        ("healthz", "/healthz"),
        ("ping_sha", "/ping/ sha"),
        ("worker_polling", "Worker"),
        ("staging_home", "Staging /"),
        ("ga4", "GA4"),
    )
    lines = ["System health:"]
    for key, label in order:
        row = checks.get(key) or {}
        state = row.get("state") or ("green" if row.get("ok") else "red")
        detail = scrub(str(row.get("detail") or row.get("label") or ""), 120)
        dot = {"green": "🟢", "red": "🔴", "gray": "⚪"}.get(state, "⚪")
        lines.append(f"{dot} {label}: {detail}")
    return "\n".join(lines)


def start_help_text(*, extended: bool = False) -> str:
    base = (
        "Olife1 Crew online. Commands: "
        "/plan /approve /deploy /rollback /status /jobs /health /help"
    )
    if not extended:
        return base
    return (
        base
        + "\n\nExamples:\n"
        "/plan Add a privacy page\n"
        "/approve <job_uuid>\n"
        "/deploy 26  → then /confirm <uuid>\n"
        "/rollback 24 → then /confirm <uuid>\n"
        "/status <job_uuid>\n"
        "/cancel <job_uuid>"
    )
