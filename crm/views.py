import json

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from agents.models import AgentJob

from . import ga4, queries


def _age_label(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 86400:
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"


def _duration_label(ms: int | None) -> str:
    if ms is None:
        return "—"
    if ms < 1000:
        return f"{ms}ms"
    sec = ms / 1000
    if sec < 60:
        return f"{sec:.1f}s"
    return f"{int(sec // 60)}m {int(sec % 60)}s"


def _enrich_job_row(job: AgentJob) -> dict:
    now = timezone.now()
    age = (now - job.created_at).total_seconds() if job.created_at else None
    return {
        "job": job,
        "short_id": str(job.id)[:8],
        "duration": _duration_label(job.duration_ms),
        "age": _age_label(age),
        "error_preview": (job.error or "")[:80],
    }


@staff_member_required
@require_GET
def dashboard(request):
    """Staff CRM observability home — Phase 4-1/4-2."""
    stats = queries.job_stats_24h()
    agents = queries.agents_live()
    deploys = queries.recent_deploys(limit=10)
    last_deploy = deploys[0] if deploys else None
    jobs = [_enrich_job_row(j) for j in queries.recent_jobs(20)]
    health = queries.system_health()

    traffic_series = ga4.fetch_traffic_last_n_days(28)
    traffic_totals = ga4.traffic_totals(traffic_series)
    top_pages = ga4.fetch_top_pages(28, limit=5)
    top_sources = ga4.fetch_traffic_sources(28, limit=3)
    sparkline_svg = ga4.sparkline_svg(traffic_series)
    ga4_available = traffic_series is not None

    last_deploy_age = None
    if last_deploy:
        last_deploy_age = _age_label(last_deploy.get("age_seconds"))

    return render(
        request,
        "crm/dashboard.html",
        {
            "page_title": "Olife CRM",
            "stats": stats,
            "agents": agents,
            "last_deploy": last_deploy,
            "last_deploy_age": last_deploy_age,
            "recent_jobs": jobs,
            "recent_deploys": deploys,
            "health": health,
            "known_agents": queries.KNOWN_AGENTS,
            "ga4_available": ga4_available,
            "traffic_totals": traffic_totals,
            "traffic_series": traffic_series or [],
            "top_pages": top_pages or [],
            "top_sources": top_sources or [],
            "sparkline_svg": sparkline_svg,
        },
    )


@staff_member_required
@require_GET
def jobs_list(request):
    agent = (request.GET.get("agent") or "").strip() or None
    status = (request.GET.get("status") or "").strip() or None
    date_from = (request.GET.get("date_from") or "").strip() or None
    date_to = (request.GET.get("date_to") or "").strip() or None
    try:
        page = int(request.GET.get("page") or 1)
    except ValueError:
        page = 1

    page_obj, meta = queries.filter_jobs(
        agent=agent,
        status=status,
        date_from=date_from,
        date_to=date_to,
        page=page,
        per_page=50,
    )
    rows = [_enrich_job_row(j) for j in page_obj.object_list]
    return render(
        request,
        "crm/jobs_list.html",
        {
            "page_title": "Agent jobs",
            "rows": rows,
            "page_obj": page_obj,
            "meta": meta,
            "filters": {
                "agent": agent or "",
                "status": status or "",
                "date_from": date_from or "",
                "date_to": date_to or "",
            },
        },
    )


@staff_member_required
@require_GET
def job_detail(request, job_id):
    job = get_object_or_404(
        AgentJob.objects.select_related("parent_job"),
        pk=job_id,
    )
    children = list(job.child_jobs.order_by("created_at"))
    result_block = queries.format_result_blocks(job.result)
    raw = queries.job_raw_payload(job)
    age = (
        (timezone.now() - job.created_at).total_seconds() if job.created_at else None
    )
    return render(
        request,
        "crm/job_detail.html",
        {
            "page_title": f"Job {str(job.id)[:8]}",
            "job": job,
            "short_id": str(job.id)[:8],
            "duration": _duration_label(job.duration_ms),
            "age": _age_label(age),
            "children": children,
            "result_block": result_block,
            "raw_json": json.dumps(raw, indent=2, ensure_ascii=False),
        },
    )


@staff_member_required
@require_GET
def deploys_list(request):
    deploys = queries.recent_deploys(limit=50)
    return render(
        request,
        "crm/deploys.html",
        {
            "page_title": "Deploys",
            "deploys": deploys,
        },
    )


@staff_member_required
@require_POST
def rollback_action(request, pr: int):
    """Enqueue deployer rollback job only — does not merge or push itself."""
    job = AgentJob.objects.create(
        agent_name="deployer",
        command=f"rollback: {pr}",
        status=AgentJob.Status.PENDING,
        created_by=AgentJob.CreatedBy.ADMIN,
    )
    messages.success(
        request,
        f"Rollback queued for PR #{pr} as job {job.id}. "
        "Worker will pick it up; this CRM action does not merge.",
    )
    return redirect("crm:jobs_list")


@staff_member_required
@require_http_methods(["GET", "POST"])
def commands(request):
    """
    Phase 5 backup control surface stub.
    POST body field `command` will hit the shared CommandRouter later.
    """
    result = None
    if request.method == "POST":
        command = (request.POST.get("command") or "").strip()
        result = {
            "accepted": bool(command),
            "command": command,
            "status": "queued_stub",
            "detail": "Command router wires up in Phase 5 (Telegram + this console).",
        }
        if request.headers.get("Accept") == "application/json":
            return JsonResponse(result)
    return render(
        request,
        "crm/commands.html",
        {"page_title": "Commands", "result": result},
    )
