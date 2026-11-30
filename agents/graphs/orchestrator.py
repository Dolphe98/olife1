"""Orchestrator — plan / approve dispatcher (Phase 3E-1). Never merges or deploys."""

from __future__ import annotations

import json
import logging
import os
import re
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypedDict
from uuid import UUID

logger = logging.getLogger(__name__)

from django.conf import settings
from django.db import close_old_connections
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph

from agents.lib.llm import GeminiError, call_gemini
from agents.models import AgentJob

ALLOWED_SUB_AGENTS = [
    "site_auditor",
    "architect",
    "backend_builder",
    "frontend_builder",
]

FORBIDDEN_TASK_KEYWORDS = (
    "merge",
    "deploy",
    "push to main",
    "production",
)

# Hard refuses for plan tasks (safety net beyond sub-agent blocklists)
BLOCKED_TASK_PATH_HINTS = (
    "config/settings.py",
    "settings.py",
    "manage.py",
    ".env",
    "migrations/",
)

MAX_STEPS = 3
MAX_ESTIMATED_LINES = 500
POLL_SECONDS = 5
MAX_WAIT_TOTAL_SEC = 15 * 60
MAX_WAIT_PER_CHILD_SEC = 10 * 60
CHILD_BATCH_SIZE = 2  # max concurrent children (3E-2 concurrency cap)


class OrchestratorState(TypedDict, total=False):
    command: str
    job_id: str
    mode: str
    task_text: str
    plan_job_id: str
    plan: dict[str, Any]
    validation: dict[str, Any]
    child_ids: list[str]
    child_results: list[dict[str, Any]]
    timed_out_children: list[str]
    aggregate: dict[str, Any]
    result: str
    error: str
    job_status: str


def _extract_json(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    if start >= 0:
        data, _ = json.JSONDecoder().raw_decode(text[start:])
        if isinstance(data, dict):
            return data
    raise RuntimeError("Plan response is not valid JSON object")


def _repo_summary_via_architect() -> str:
    """Lightweight architect scan+diff (no narrate / no report row)."""
    try:
        from agents.graphs.architect import diff, scan

        state: dict[str, Any] = {"command": "audit current state for orchestrator plan"}
        state.update(scan(state) or {})
        state.update(diff(state) or {})
        payload = state.get("diff") or state.get("json_payload") or {}
        return json.dumps(payload, indent=2)[:12000]
    except Exception as exc:
        return json.dumps({"architect_error": str(exc)[:500]})


def route(state: OrchestratorState) -> OrchestratorState:
    command = (state.get("command") or "").strip()
    lower = command.lower()
    if lower.startswith("plan:"):
        task = command.split(":", 1)[1].strip()
        if not task:
            return {
                "mode": "FAIL",
                "error": "unknown mode: empty plan task",
                "job_status": AgentJob.Status.FAILED,
            }
        return {"mode": "PLAN", "task_text": task, "error": ""}
    if lower.startswith("approve:"):
        raw = command.split(":", 1)[1].strip()
        if not raw:
            return {
                "mode": "FAIL",
                "error": "unknown mode: empty approve job uuid",
                "job_status": AgentJob.Status.FAILED,
            }
        return {"mode": "APPROVE", "plan_job_id": raw, "error": ""}
    return {
        "mode": "FAIL",
        "error": "unknown mode: command must start with 'plan: ' or 'approve: '",
        "job_status": AgentJob.Status.FAILED,
    }


def plan(state: OrchestratorState) -> OrchestratorState:
    if state.get("mode") != "PLAN":
        return {}
    task = (state.get("task_text") or "").strip()
    task_l = task.lower()
    for hint in BLOCKED_TASK_PATH_HINTS:
        if hint.lower() in task_l:
            return {
                "plan": {},
                "error": f"owner task references blocked path/hint '{hint}'",
                "job_status": AgentJob.Status.FAILED,
            }
    for kw in FORBIDDEN_TASK_KEYWORDS:
        if kw in task_l:
            return {
                "plan": {},
                "error": f"owner task contains blocked keyword '{kw}'",
                "job_status": AgentJob.Status.FAILED,
            }
    repo = _repo_summary_via_architect()
    model_name = getattr(settings, "GEMINI_MODEL", None) or os.environ.get(
        "GEMINI_MODEL", "gemini-3.5-flash"
    )
    prompt = (
        "You are the Orchestrator planner for olife1 (Django + templates).\n"
        "Return ONE JSON object only (no markdown) with this exact shape:\n"
        "{\n"
        '  "steps": [\n'
        '    {"agent": "<name>", "task": "<concrete task for that agent>", '
        '"reason": "<why>", "estimated_lines": <int>}\n'
        "  ],\n"
        '  "summary": "<one paragraph>",\n'
        '  "risks": ["<concern>", ...]\n'
        "}\n\n"
        f"ALLOWED agents for steps (ONLY these): {json.dumps(ALLOWED_SUB_AGENTS)}\n"
        "FORBIDDEN agents: orchestrator, deployer, echo.\n"
        f"Max steps: {MAX_STEPS}. Max total estimated_lines: {MAX_ESTIMATED_LINES}.\n"
        "Do NOT plan merges, deploys, production changes, or main-branch pushes.\n"
        "Do NOT plan edits to config/settings.py, migrations, or .env.\n"
        "Prefer the smallest number of steps that satisfies the task.\n\n"
        f"OWNER TASK:\n{task}\n\n"
        f"REPO DRIFT SUMMARY (architect):\n{repo}\n"
    )
    try:
        raw = call_gemini(
            prompt,
            model=model_name,
            temperature=0.2,
            expect_json=True,
            timeout=90.0,
        )
        data = _extract_json(raw)
    except (GeminiError, RuntimeError, json.JSONDecodeError) as exc:
        return {
            "plan": {},
            "error": f"plan generation failed: {exc}",
            "job_status": AgentJob.Status.FAILED,
        }
    return {"plan": data, "error": ""}


def validate_plan(state: OrchestratorState) -> OrchestratorState:
    if state.get("mode") != "PLAN":
        return {}
    if state.get("error"):
        return {
            "validation": {"ok": False, "reason": state["error"]},
            "job_status": AgentJob.Status.FAILED,
        }

    plan_data = state.get("plan") or {}
    if not isinstance(plan_data, dict):
        return {
            "validation": {"ok": False, "reason": "plan JSON must be an object"},
            "job_status": AgentJob.Status.FAILED,
        }

    steps = plan_data.get("steps")
    summary = plan_data.get("summary")
    risks = plan_data.get("risks")
    if not isinstance(steps, list) or not steps:
        return {
            "validation": {"ok": False, "reason": "plan.steps must be a non-empty list"},
            "job_status": AgentJob.Status.FAILED,
        }
    if not isinstance(summary, str) or not summary.strip():
        return {
            "validation": {"ok": False, "reason": "plan.summary must be a non-empty string"},
            "job_status": AgentJob.Status.FAILED,
        }
    if risks is None:
        risks = []
        plan_data["risks"] = risks
    if not isinstance(risks, list):
        return {
            "validation": {"ok": False, "reason": "plan.risks must be a list"},
            "job_status": AgentJob.Status.FAILED,
        }
    if len(steps) > MAX_STEPS:
        return {
            "validation": {
                "ok": False,
                "reason": f"too many steps: {len(steps)} > {MAX_STEPS}",
            },
            "job_status": AgentJob.Status.FAILED,
        }

    total_lines = 0
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            return {
                "validation": {"ok": False, "reason": f"step[{i}] must be an object"},
                "job_status": AgentJob.Status.FAILED,
            }
        agent = str(step.get("agent") or "").strip()
        task = str(step.get("task") or "").strip()
        reason = str(step.get("reason") or "").strip()
        if agent not in ALLOWED_SUB_AGENTS:
            return {
                "validation": {
                    "ok": False,
                    "reason": f"step[{i}].agent '{agent}' not in ALLOWED_SUB_AGENTS",
                },
                "job_status": AgentJob.Status.FAILED,
            }
        if not task or not reason:
            return {
                "validation": {
                    "ok": False,
                    "reason": f"step[{i}] requires non-empty task and reason",
                },
                "job_status": AgentJob.Status.FAILED,
            }
        task_l = task.lower()
        for kw in FORBIDDEN_TASK_KEYWORDS:
            if kw in task_l:
                return {
                    "validation": {
                        "ok": False,
                        "reason": f"step[{i}].task contains blocked keyword '{kw}'",
                    },
                    "job_status": AgentJob.Status.FAILED,
                }
        for hint in BLOCKED_TASK_PATH_HINTS:
            if hint.lower() in task_l:
                return {
                    "validation": {
                        "ok": False,
                        "reason": (
                            f"step[{i}].task references blocked path/hint '{hint}'"
                        ),
                    },
                    "job_status": AgentJob.Status.FAILED,
                }
        est = step.get("estimated_lines")
        if est is None:
            est = 80
        try:
            est_i = int(est)
        except (TypeError, ValueError):
            return {
                "validation": {
                    "ok": False,
                    "reason": f"step[{i}].estimated_lines must be an int",
                },
                "job_status": AgentJob.Status.FAILED,
            }
        if est_i < 0:
            return {
                "validation": {
                    "ok": False,
                    "reason": f"step[{i}].estimated_lines must be >= 0",
                },
                "job_status": AgentJob.Status.FAILED,
            }
        step["estimated_lines"] = est_i
        total_lines += est_i

    if total_lines > MAX_ESTIMATED_LINES:
        return {
            "validation": {
                "ok": False,
                "reason": (
                    f"estimated lines {total_lines} exceeds max {MAX_ESTIMATED_LINES}"
                ),
            },
            "job_status": AgentJob.Status.FAILED,
        }

    # Also refuse if the original owner task itself targets blocked paths
    owner = (state.get("task_text") or "").lower()
    for hint in BLOCKED_TASK_PATH_HINTS:
        if hint.lower() in owner:
            return {
                "validation": {
                    "ok": False,
                    "reason": f"owner task references blocked path/hint '{hint}'",
                },
                "job_status": AgentJob.Status.FAILED,
            }

    return {
        "plan": plan_data,
        "validation": {"ok": True, "reason": ""},
        "job_status": AgentJob.Status.PLANNED,
        "error": "",
    }


def _parse_child_result(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {"raw": raw[:1000]}
    except json.JSONDecodeError:
        return {"raw": raw[:1000]}


def _execute_child_job(child: AgentJob) -> None:
    """Run a child agent in-process so a single worker can finish the DAG."""
    close_old_connections()
    child.status = AgentJob.Status.RUNNING
    child.started_at = datetime.now(timezone.utc)
    child.save(update_fields=["status", "started_at"])
    started = time.perf_counter()
    try:
        if child.agent_name == "site_auditor":
            from agents.graphs.site_auditor import run_site_auditor

            result = run_site_auditor(
                child.command, thread_id=str(child.id), job_id=str(child.id)
            )
        elif child.agent_name == "architect":
            from agents.graphs.architect import run_architect

            result = run_architect(
                child.command, thread_id=str(child.id), job_id=str(child.id)
            )
        elif child.agent_name == "backend_builder":
            from agents.graphs.backend_builder import run_backend_builder

            result = run_backend_builder(
                child.command, thread_id=str(child.id), job_id=str(child.id)
            )
        elif child.agent_name == "frontend_builder":
            from agents.graphs.frontend_builder import run_frontend_builder

            result = run_frontend_builder(
                child.command, thread_id=str(child.id), job_id=str(child.id)
            )
        else:
            raise NotImplementedError(f"unsupported sub-agent: {child.agent_name}")

        child.status = AgentJob.Status.SUCCEEDED
        child.result = result
        child.error = None
        child.finished_at = datetime.now(timezone.utc)
        child.duration_ms = int((time.perf_counter() - started) * 1000)
        child.save(
            update_fields=[
                "status",
                "result",
                "error",
                "finished_at",
                "duration_ms",
            ]
        )
    except Exception as exc:
        err = str(exc) or traceback.format_exc(limit=5)
        result_json = None
        if child.agent_name in ("backend_builder", "frontend_builder") and err.strip().startswith(
            "{"
        ):
            result_json = err[:8000]
            try:
                parsed = json.loads(err)
                err = str(parsed.get("reason") or err)[:8000]
            except Exception:
                pass
        child.status = AgentJob.Status.FAILED
        child.error = err[:8000]
        child.finished_at = datetime.now(timezone.utc)
        child.duration_ms = int((time.perf_counter() - started) * 1000)
        fields = ["status", "error", "finished_at", "duration_ms"]
        if result_json is not None:
            child.result = result_json
            fields.append("result")
        child.save(update_fields=fields)


def dispatch(state: OrchestratorState) -> OrchestratorState:
    if state.get("mode") != "APPROVE":
        return {}
    parent_id = (state.get("job_id") or "").strip()
    plan_job_id = (state.get("plan_job_id") or "").strip()
    try:
        UUID(plan_job_id)
    except (ValueError, TypeError):
        return {
            "error": f"invalid plan job uuid: {plan_job_id}",
            "job_status": AgentJob.Status.FAILED,
            "child_ids": [],
        }

    plan_job = AgentJob.objects.filter(pk=plan_job_id, agent_name="orchestrator").first()
    if plan_job is None:
        return {
            "error": f"plan job not found: {plan_job_id}",
            "job_status": AgentJob.Status.FAILED,
            "child_ids": [],
        }
    if plan_job.status != AgentJob.Status.PLANNED:
        return {
            "error": (
                f"plan job {plan_job_id} status is {plan_job.status}, expected PLANNED"
            ),
            "job_status": AgentJob.Status.FAILED,
            "child_ids": [],
        }

    try:
        plan_data = json.loads(plan_job.result or "")
    except json.JSONDecodeError:
        return {
            "error": "plan job result is not valid JSON",
            "job_status": AgentJob.Status.FAILED,
            "child_ids": [],
        }

    # Accept either raw plan or wrapped finalize payload
    if "steps" not in plan_data and isinstance(plan_data.get("plan"), dict):
        plan_data = plan_data["plan"]
    steps = plan_data.get("steps") or []
    if not isinstance(steps, list) or not steps:
        return {
            "error": "plan has no steps to dispatch",
            "job_status": AgentJob.Status.FAILED,
            "child_ids": [],
        }

    # Re-validate before dispatch (never trust stored JSON blindly)
    reval = validate_plan(
        {
            "mode": "PLAN",
            "plan": plan_data,
            "task_text": plan_data.get("summary") or "",
            "error": "",
        }
    )
    if not (reval.get("validation") or {}).get("ok"):
        reason = (reval.get("validation") or {}).get("reason") or "re-validation failed"
        return {
            "error": reason,
            "job_status": AgentJob.Status.FAILED,
            "child_ids": [],
        }

    parent = AgentJob.objects.filter(pk=parent_id).first()
    if parent is None:
        return {
            "error": f"approve parent job missing: {parent_id}",
            "job_status": AgentJob.Status.FAILED,
            "child_ids": [],
        }

    child_ids: list[str] = []
    for step in steps:
        # Create as RUNNING so a separate worker replica cannot claim the
        # same PENDING child and race git push on the agent branch.
        child = AgentJob.objects.create(
            agent_name=str(step["agent"]).strip(),
            command=str(step["task"]).strip(),
            status=AgentJob.Status.RUNNING,
            created_by=AgentJob.CreatedBy.ORCHESTRATOR,
            parent_job=parent,
            started_at=datetime.now(timezone.utc),
        )
        child_ids.append(str(child.id))

    return {
        "plan": plan_data,
        "child_ids": child_ids,
        "error": "",
    }


def _log_concurrency(message: str) -> None:
    logger.info(message)
    try:
        audit_dir = Path("logs/audit")
        audit_dir.mkdir(parents=True, exist_ok=True)
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        path = audit_dir / f"{day}.md"
        with path.open("a", encoding="utf-8") as fh:
            fh.write(
                f"\n- orchestrator concurrency: {message} "
                f"({datetime.now(timezone.utc).isoformat()})\n"
            )
    except Exception:
        pass


def _run_child_batch(batch_ids: list[str]) -> None:
    """Execute up to CHILD_BATCH_SIZE children concurrently."""
    close_old_connections()
    children = list(AgentJob.objects.filter(id__in=batch_ids))
    if not children:
        return

    def _run_one(child_id: str) -> None:
        close_old_connections()
        child = AgentJob.objects.filter(pk=child_id).first()
        if child is None:
            return
        if child.finished_at is not None:
            return
        if child.status not in (AgentJob.Status.PENDING, AgentJob.Status.RUNNING):
            return
        _execute_child_job(child)

    _log_concurrency(
        f"batch start size={len(children)} ids={[str(c.id) for c in children]} "
        f"agents={[c.agent_name for c in children]}"
    )
    with ThreadPoolExecutor(max_workers=CHILD_BATCH_SIZE) as pool:
        futures = [pool.submit(_run_one, str(c.id)) for c in children]
        for fut in as_completed(futures):
            fut.result()
    close_old_connections()
    _log_concurrency(f"batch done size={len(children)}")


def wait(state: OrchestratorState) -> OrchestratorState:
    if state.get("mode") != "APPROVE":
        return {}
    if state.get("error") and not state.get("child_ids"):
        return {}

    child_ids = list(state.get("child_ids") or [])
    if not child_ids:
        return {
            "error": state.get("error") or "no child jobs to wait on",
            "job_status": AgentJob.Status.FAILED,
            "child_results": [],
            "timed_out_children": [],
        }

    started_at = time.monotonic()
    timed_out: list[str] = []

    # Batch dispatch: run at most CHILD_BATCH_SIZE children at once.
    for i in range(0, len(child_ids), CHILD_BATCH_SIZE):
        batch = child_ids[i : i + CHILD_BATCH_SIZE]
        if time.monotonic() - started_at > MAX_WAIT_TOTAL_SEC:
            timed_out.extend(batch)
            for cid in batch:
                child = AgentJob.objects.filter(pk=cid).first()
                if child and child.finished_at is None:
                    child.status = AgentJob.Status.FAILED
                    child.error = (child.error or "") + " | parent wait timed out (>15 min)"
                    child.finished_at = datetime.now(timezone.utc)
                    child.save(update_fields=["status", "error", "finished_at"])
            break

        batch_started = time.monotonic()
        try:
            _run_child_batch(batch)
        except Exception as exc:
            for cid in batch:
                child = AgentJob.objects.filter(pk=cid).first()
                if child and child.finished_at is None:
                    child.status = AgentJob.Status.FAILED
                    child.error = f"batch execution error: {exc}"[:8000]
                    child.finished_at = datetime.now(timezone.utc)
                    child.save(update_fields=["status", "error", "finished_at"])

        # Per-child timeout within batch
        for cid in batch:
            child = AgentJob.objects.filter(pk=cid).first()
            if child is None:
                continue
            if child.finished_at is None and (
                time.monotonic() - batch_started > MAX_WAIT_PER_CHILD_SEC
            ):
                timed_out.append(cid)
                child.status = AgentJob.Status.FAILED
                child.error = (child.error or "") + " | timed out (>10 min)"
                child.finished_at = datetime.now(timezone.utc)
                child.save(update_fields=["status", "error", "finished_at"])

        # Brief poll settle
        time.sleep(min(POLL_SECONDS, 1))

    close_old_connections()
    results: list[dict[str, Any]] = []
    for cid in child_ids:
        child = AgentJob.objects.filter(pk=cid).first()
        if child is None:
            results.append(
                {
                    "child_id": cid,
                    "agent": "?",
                    "status": "MISSING",
                    "pr_url": None,
                    "diff_summary": {},
                    "error": "child row missing",
                }
            )
            continue
        parsed = _parse_child_result(child.result)
        results.append(
            {
                "child_id": cid,
                "agent": child.agent_name,
                "status": child.status,
                "pr_url": parsed.get("pr_url"),
                "diff_summary": parsed.get("diff_summary") or {},
                "error": child.error or "",
            }
        )

    out: OrchestratorState = {
        "child_results": results,
        "timed_out_children": timed_out,
    }
    if timed_out:
        out["error"] = f"child timeout(s): {', '.join(timed_out)}"
        out["job_status"] = AgentJob.Status.FAILED
    return out


def aggregate(state: OrchestratorState) -> OrchestratorState:
    if state.get("mode") != "APPROVE":
        return {}

    steps = list(state.get("child_results") or [])
    timed_out = list(state.get("timed_out_children") or [])
    if not steps and state.get("error"):
        return {
            "aggregate": {
                "steps": [],
                "overall": "FAILED",
                "error": state.get("error"),
                "timed_out_children": timed_out,
            },
            "job_status": AgentJob.Status.FAILED,
        }

    statuses = [s.get("status") for s in steps]
    any_ok = any(s == AgentJob.Status.SUCCEEDED for s in statuses)
    any_fail = any(s != AgentJob.Status.SUCCEEDED for s in statuses) or bool(timed_out)

    if statuses and all(s == AgentJob.Status.SUCCEEDED for s in statuses) and not timed_out:
        overall = "SUCCEEDED"
        job_status = AgentJob.Status.SUCCEEDED
    elif any_ok and any_fail:
        overall = "PARTIAL"
        job_status = AgentJob.Status.FAILED
    else:
        overall = "FAILED"
        job_status = AgentJob.Status.FAILED

    return {
        "aggregate": {
            "steps": steps,
            "overall": overall,
            "timed_out_children": timed_out,
            "plan_summary": (state.get("plan") or {}).get("summary"),
        },
        "job_status": job_status,
        "error": state.get("error") or "",
    }


def finalize(state: OrchestratorState) -> OrchestratorState:
    mode = state.get("mode") or "FAIL"
    job_status = state.get("job_status") or AgentJob.Status.FAILED
    job_id = (state.get("job_id") or "").strip()

    if mode == "FAIL":
        payload = {
            "ok": False,
            "mode": mode,
            "error": state.get("error") or "unknown mode",
            "job_status": AgentJob.Status.FAILED,
        }
        return {
            "result": json.dumps(payload, indent=2),
            "error": payload["error"],
            "job_status": AgentJob.Status.FAILED,
        }

    if mode == "PLAN":
        validation = state.get("validation") or {}
        if not validation.get("ok"):
            reason = validation.get("reason") or state.get("error") or "validation failed"
            payload = {
                "ok": False,
                "mode": "PLAN",
                "error": reason,
                "validation": validation,
                "plan": state.get("plan") or {},
                "job_status": AgentJob.Status.FAILED,
            }
            return {
                "result": json.dumps(payload, indent=2),
                "error": reason,
                "job_status": AgentJob.Status.FAILED,
            }

        plan_data = state.get("plan") or {}
        approve_hint = (
            f"Plan ready. Approve with: agent_submit orchestrator "
            f"'approve: {job_id}'"
        )
        payload = {
            "ok": True,
            "mode": "PLAN",
            "job_status": AgentJob.Status.PLANNED,
            "message": approve_hint,
            "plan": plan_data,
            "steps": plan_data.get("steps") or [],
            "summary": plan_data.get("summary"),
            "risks": plan_data.get("risks") or [],
        }
        return {
            "result": json.dumps(payload, indent=2),
            "error": "",
            "job_status": AgentJob.Status.PLANNED,
        }

    # APPROVE
    agg = state.get("aggregate") or {}
    overall = agg.get("overall") or "FAILED"
    payload = {
        "ok": overall == "SUCCEEDED",
        "mode": "APPROVE",
        "job_status": job_status,
        "overall": overall,
        "steps": agg.get("steps") or [],
        "plan_summary": agg.get("plan_summary"),
        "timed_out_children": agg.get("timed_out_children") or [],
        "error": state.get("error") or "",
        "plan_job_id": state.get("plan_job_id"),
    }
    return {
        "result": json.dumps(payload, indent=2),
        "error": payload["error"] if job_status == AgentJob.Status.FAILED else "",
        "job_status": job_status,
    }


def _route_after_route(state: OrchestratorState) -> str:
    mode = state.get("mode")
    if mode == "PLAN":
        return "plan"
    if mode == "APPROVE":
        return "dispatch"
    return "finalize"


def _after_validate(state: OrchestratorState) -> str:
    # Always finalize (success → PLANNED payload; failure → FAILED payload)
    return "finalize"


def build_graph(checkpointer: PostgresSaver):
    builder = StateGraph(OrchestratorState)
    builder.add_node("route", route)
    builder.add_node("plan", plan)
    builder.add_node("validate_plan", validate_plan)
    builder.add_node("dispatch", dispatch)
    builder.add_node("wait", wait)
    builder.add_node("aggregate", aggregate)
    builder.add_node("finalize", finalize)

    builder.add_edge(START, "route")
    builder.add_conditional_edges(
        "route",
        _route_after_route,
        {"plan": "plan", "dispatch": "dispatch", "finalize": "finalize"},
    )
    builder.add_edge("plan", "validate_plan")
    builder.add_conditional_edges(
        "validate_plan",
        _after_validate,
        {"finalize": "finalize"},
    )
    builder.add_edge("dispatch", "wait")
    builder.add_edge("wait", "aggregate")
    builder.add_edge("aggregate", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile(checkpointer=checkpointer)


def _checkpoint_conn_string() -> str:
    candidates = [
        os.environ.get("LANGGRAPH_DATABASE_URL", "").strip(),
        getattr(settings, "DIRECT_URL", "") or os.environ.get("DIRECT_URL", "").strip(),
        os.environ.get("DATABASE_URL", "").strip(),
    ]
    ordered = []
    for url in candidates:
        if not url:
            continue
        if ":6543" in url:
            continue
        ordered.append(url)
    for url in ordered:
        if "pooler.supabase.com" in url:
            return url
    if ordered:
        return ordered[0]
    raise RuntimeError(
        "Need LANGGRAPH_DATABASE_URL, DATABASE_URL (session :5432), or DIRECT_URL "
        "for langgraph-checkpoint-postgres (not transaction pooler :6543)"
    )


def run_orchestrator(
    command: str, thread_id: str, job_id: str | None = None
) -> tuple[str, str]:
    """
    Invoke Orchestrator. Returns (result_json, job_status).
    job_status is PLANNED | SUCCEEDED | FAILED for the worker to persist.
    """
    conn = _checkpoint_conn_string()
    with PostgresSaver.from_conn_string(conn) as checkpointer:
        checkpointer.setup()
        graph = build_graph(checkpointer)
        out = graph.invoke(
            {
                "command": command,
                "job_id": job_id or thread_id,
            },
            config={"configurable": {"thread_id": thread_id}},
        )
    result = (out.get("result") or "").strip()
    job_status = (out.get("job_status") or AgentJob.Status.FAILED).strip()
    error = (out.get("error") or "").strip()
    if job_status == AgentJob.Status.FAILED:
        raise RuntimeError(result or error or "orchestrator failed")
    if not result:
        raise RuntimeError("Orchestrator returned empty result")
    return result, job_status
