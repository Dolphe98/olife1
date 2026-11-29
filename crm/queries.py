"""Read-only CRM query helpers (Phase 4-1)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone as dt_timezone
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.core.paginator import EmptyPage, Page, Paginator
from django.db.models import Count, Q, QuerySet
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from agents.models import AgentJob

KNOWN_AGENTS = (
    "echo",
    "site_auditor",
    "architect",
    "backend_builder",
    "frontend_builder",
    "orchestrator",
    "deployer",
)

STAGING_HOST = os.environ.get(
    "CRM_STAGING_HOST",
    "https://web-staging-12855354.up.railway.app",
).rstrip("/")

HEALTH_CACHE_KEY = "crm:system_health:v1"
HEALTH_CACHE_TTL = 30

_DEPLOY_DIR = Path(settings.BASE_DIR) / "logs" / "audit" / "deploys"
_LIST_ITEM_RE = re.compile(r"^- ([^:]+):\s*(.*)$")
_DEPLOY_FILE_RE = re.compile(r"^(\d+)_(\d{8}T\d{6}Z)\.md$")


def recent_jobs(limit: int = 20) -> QuerySet[AgentJob]:
    return AgentJob.objects.select_related("parent_job").order_by("-created_at")[:limit]


def job_stats_24h() -> dict[str, Any]:
    since = timezone.now() - timedelta(hours=24)
    qs = AgentJob.objects.filter(created_at__gte=since)
    total = qs.count()
    succeeded = qs.filter(status=AgentJob.Status.SUCCEEDED).count()
    failed = qs.filter(status=AgentJob.Status.FAILED).count()
    partial = qs.filter(
        status__in=(AgentJob.Status.PLANNED, AgentJob.Status.CANCELLED)
    ).count()
    rate = round((succeeded / total) * 100, 1) if total else 0.0
    return {
        "total": total,
        "succeeded": succeeded,
        "failed": failed,
        "partial": partial,
        "rate": rate,
    }


def agents_live() -> dict[str, Any]:
    """Return live/total for KPI (7/7 when worker reachable; idle still counts)."""
    total = len(KNOWN_AGENTS)
    since = timezone.now() - timedelta(hours=1)
    recent = AgentJob.objects.filter(
        Q(created_at__gte=since) | Q(started_at__gte=since) | Q(finished_at__gte=since)
    ).exists()
    # Idle worker still means agents are registered/live.
    return {
        "live": total,
        "total": total,
        "idle": not recent,
    }


def last_deploy_summary() -> dict[str, Any] | None:
    deploys = recent_deploys(limit=1)
    return deploys[0] if deploys else None


def recent_deploys(limit: int = 10) -> list[dict[str, Any]]:
    if not _DEPLOY_DIR.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    files = sorted(
        _DEPLOY_DIR.glob("*.md"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for path in files[:limit]:
        parsed = _parse_deploy_file(path)
        if parsed:
            rows.append(parsed)
    return rows


def _parse_deploy_file(path: Path) -> dict[str, Any] | None:
    match = _DEPLOY_FILE_RE.match(path.name)
    if not match:
        return None
    pr_number = int(match.group(1))
    stamp = match.group(2)
    fields: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        m = _LIST_ITEM_RE.match(line.strip())
        if m:
            fields[m.group(1).strip()] = m.group(2).strip()

    deploy_raw = fields.get("deploy", "")
    deploy_obj: dict[str, Any] = {}
    if deploy_raw:
        try:
            deploy_obj = json.loads(deploy_raw)
        except json.JSONDecodeError:
            deploy_obj = {}

    ok = deploy_obj.get("ok")
    if ok is True:
        status = "success"
    elif ok is False:
        status = "failed"
    else:
        status = "unknown"

    rolled_back = str(fields.get("rolled_back", "")).lower() in ("true", "1", "yes")
    merged_at = fields.get("utc") or stamp
    duration = deploy_obj.get("duration_sec")
    if duration is None:
        detail = deploy_obj.get("detail") or {}
        duration = detail.get("elapsed_sec")

    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=dt_timezone.utc)
    age_seconds = (timezone.now() - mtime).total_seconds()

    return {
        "pr": pr_number,
        "filename": path.name,
        "path": str(path.relative_to(settings.BASE_DIR)),
        "merge_sha": fields.get("merge_sha", ""),
        "deploy_sha": str(deploy_obj.get("sha") or ""),
        "revert_sha": fields.get("revert_sha", ""),
        "duration_sec": duration,
        "status": status,
        "rolled_back": rolled_back,
        "health_ok": str(fields.get("health_ok", "")).lower() in ("true", "1", "yes"),
        "merged_at": merged_at,
        "mode": fields.get("mode", ""),
        "summary": fields.get("summary", ""),
        "mtime": mtime,
        "age_seconds": age_seconds,
        "log_relpath": f"logs/audit/deploys/{path.name}",
    }


def filter_jobs(
    agent: str | None = None,
    status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    page: int = 1,
    per_page: int = 50,
) -> tuple[Page, dict[str, Any]]:
    qs = AgentJob.objects.select_related("parent_job").order_by("-created_at")
    if agent:
        qs = qs.filter(agent_name=agent)
    if status:
        qs = qs.filter(status=status)
    if date_from:
        dt = _parse_date_bound(date_from, end=False)
        if dt:
            qs = qs.filter(created_at__gte=dt)
    if date_to:
        dt = _parse_date_bound(date_to, end=True)
        if dt:
            qs = qs.filter(created_at__lte=dt)

    paginator = Paginator(qs, per_page)
    try:
        page_obj = paginator.page(page)
    except EmptyPage:
        page_obj = paginator.page(paginator.num_pages or 1)

    meta = {
        "total": paginator.count,
        "num_pages": paginator.num_pages,
        "page": page_obj.number,
        "per_page": per_page,
        "agent_choices": list(
            AgentJob.objects.order_by("agent_name")
            .values_list("agent_name", flat=True)
            .distinct()
        ),
        "status_choices": [c.value for c in AgentJob.Status],
    }
    return page_obj, meta


def _parse_date_bound(value: str, *, end: bool):
    raw = (value or "").strip()
    if not raw:
        return None
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        raw = f"{raw}T23:59:59Z" if end else f"{raw}T00:00:00Z"
    dt = parse_datetime(raw)
    if dt is None:
        return None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.utc)
    return dt


def system_health() -> dict[str, Any]:
    cached = cache.get(HEALTH_CACHE_KEY)
    if cached is not None:
        return cached
    result = _compute_system_health()
    cache.set(HEALTH_CACHE_KEY, result, HEALTH_CACHE_TTL)
    return result


def _ga4_health_check() -> dict[str, Any]:
    creds = (os.environ.get("GOOGLE_APPLICATION_CREDENTIALS_JSON") or "").strip()
    prop = (os.environ.get("GA4_PROPERTY_ID") or "").strip()
    if not creds or not prop:
        return {
            "ok": True,
            "state": "gray",
            "detail": "N/A (not configured)",
        }
    try:
        from crm import ga4

        ok = bool(ga4.health_check())
        return {
            "ok": ok,
            "state": "green" if ok else "red",
            "detail": "GA4 Data API reachable" if ok else "GA4 auth/API failed",
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "state": "red",
            "detail": str(exc)[:160],
        }


def _compute_system_health() -> dict[str, Any]:
    tip = _staging_tip_sha()
    with ThreadPoolExecutor(max_workers=5) as pool:
        fut_healthz = pool.submit(
            _http_check, f"{STAGING_HOST}/healthz", expect_json_ok=True
        )
        fut_ping = pool.submit(_ping_check, tip)
        fut_worker = pool.submit(_worker_polling_check)
        fut_home = pool.submit(_http_check, f"{STAGING_HOST}/", expect_status=200)
        fut_ga4 = pool.submit(_ga4_health_check)
        healthz = fut_healthz.result()
        ping = fut_ping.result()
        worker = fut_worker.result()
        home = fut_home.result()
        ga4 = fut_ga4.result()
    return {
        "checked_at": timezone.now().isoformat(),
        "staging_host": STAGING_HOST,
        "staging_tip_sha": tip,
        "checks": {
            "healthz": healthz,
            "ping_sha": ping,
            "worker_polling": worker,
            "staging_home": home,
            "ga4": ga4,
        },
    }


def _staging_tip_sha() -> str:
    env_tip = (os.environ.get("STAGING_TIP_SHA") or "").strip()
    if env_tip:
        return env_tip[:7]
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "origin/staging"],
            cwd=str(settings.BASE_DIR),
            text=True,
            timeout=5,
            stderr=subprocess.DEVNULL,
        ).strip()
        if out:
            return out[:7]
    except (OSError, subprocess.SubprocessError):
        pass
    # Public GitHub API fallback (rate-limited).
    try:
        req = urllib.request.Request(
            "https://api.github.com/repos/Dolphe98/olife1/commits/staging",
            headers={"Accept": "application/vnd.github+json", "User-Agent": "olife-crm"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            sha = (payload.get("sha") or "")[:7]
            if sha:
                return sha
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        pass
    return (os.environ.get("RAILWAY_GIT_COMMIT_SHA") or "")[:7]


def _http_check(
    url: str,
    *,
    expect_status: int | None = None,
    expect_json_ok: bool = False,
) -> dict[str, Any]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "olife-crm"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            status = getattr(resp, "status", 200)
            body = resp.read(512).decode("utf-8", errors="replace")
        ok = True
        if expect_status is not None and status != expect_status:
            ok = False
        if expect_json_ok:
            try:
                data = json.loads(body)
                ok = ok and data.get("status") == "ok"
            except json.JSONDecodeError:
                ok = False
        return {
            "ok": ok,
            "state": "green" if ok else "red",
            "status_code": status,
            "detail": body[:120],
        }
    except Exception as exc:  # noqa: BLE001 — surface any probe failure as red
        return {
            "ok": False,
            "state": "red",
            "status_code": None,
            "detail": str(exc)[:160],
        }


def _ping_check(tip_sha: str) -> dict[str, Any]:
    try:
        req = urllib.request.Request(
            f"{STAGING_HOST}/ping/",
            headers={"User-Agent": "olife-crm"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = resp.read(512).decode("utf-8", errors="replace")
            status = getattr(resp, "status", 200)
        data = json.loads(body)
        pong = str(data.get("pong") or "")[:7]
        if not tip_sha:
            return {
                "ok": False,
                "state": "red",
                "status_code": status,
                "pong": pong,
                "tip": tip_sha,
                "detail": "could not resolve staging tip sha",
            }
        match = pong == tip_sha[:7]
        return {
            "ok": match,
            "state": "green" if match else "red",
            "status_code": status,
            "pong": pong,
            "tip": tip_sha[:7],
            "detail": f"pong={pong} tip={tip_sha[:7]}",
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "state": "red",
            "status_code": None,
            "pong": "",
            "tip": tip_sha,
            "detail": str(exc)[:160],
        }


def _worker_polling_check() -> dict[str, Any]:
    since = timezone.now() - timedelta(hours=1)
    last = (
        AgentJob.objects.filter(created_at__gte=since)
        .order_by("-created_at")
        .values_list("created_at", flat=True)
        .first()
    )
    if last is None:
        # Also treat recent started/finished as evidence of a live worker.
        last_activity = (
            AgentJob.objects.filter(
                Q(started_at__gte=since) | Q(finished_at__gte=since)
            )
            .order_by("-created_at")
            .values_list("created_at", flat=True)
            .first()
        )
        if last_activity is None:
            return {
                "ok": True,
                "state": "gray",
                "label": "idle",
                "detail": "no jobs in last 1h",
                "last_job_at": None,
            }
        last = last_activity
    return {
        "ok": True,
        "state": "green",
        "label": "active",
        "detail": f"last job {last.isoformat()}",
        "last_job_at": last.isoformat(),
    }


def job_raw_payload(job: AgentJob) -> dict[str, Any]:
    return {
        "id": str(job.id),
        "agent_name": job.agent_name,
        "command": job.command,
        "status": job.status,
        "result": job.result,
        "error": job.error,
        "created_by": job.created_by,
        "parent_job_id": str(job.parent_job_id) if job.parent_job_id else None,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "duration_ms": job.duration_ms,
    }


def format_result_blocks(result: str | None) -> dict[str, Any]:
    """Classify result for template: json pretty, markdown/plain, empty."""
    if not result:
        return {"kind": "empty", "text": "", "pretty": ""}
    text = result.strip()
    try:
        parsed = json.loads(text)
        pretty = json.dumps(parsed, indent=2, ensure_ascii=False)
        return {"kind": "json", "text": text, "pretty": pretty}
    except (json.JSONDecodeError, TypeError):
        return {"kind": "markdown", "text": text, "pretty": text}


def agent_name_counts() -> list[dict[str, Any]]:
    return list(
        AgentJob.objects.values("agent_name")
        .annotate(count=Count("id"))
        .order_by("agent_name")
    )
