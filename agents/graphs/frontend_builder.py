"""FrontendBuilder — second write-capable agent (Phase 3D-2).

Whitelist-only: templates/** and static/{css,js,img}/**. Opens PRs into
staging. Never merges.
"""

from __future__ import annotations

import difflib
import fnmatch
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, TypedDict
from urllib.parse import quote

import certifi
import httpx
from django.conf import settings
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph

from agents.result_schema import (
    dumps_frontend_builder_result,
    empty_frontend_builder_result,
)

# Hardcoded whitelist — enforced in validate() BEFORE any writes.
ALLOWED_PATH_PATTERNS: list[str] = [
    "templates/**",
    "static/css/**",
    "static/js/**",
    "static/img/**",
]

MAX_FILES_PER_JOB = 5
MAX_LINES_CHANGED = 300
BASE_BRANCH = "staging"
GITHUB_OWNER = "Dolphe98"
GITHUB_REPO = "olife1"
AGENT_LABEL = "agent-generated"
BRANCH_PREFIX = "agent/frontend/"


class FrontendBuilderState(TypedDict, total=False):
    command: str
    job_id: str
    plan: dict[str, Any]
    validation: dict[str, Any]
    work_dir: str
    branch: str
    files_changed: list[str]
    django_check: dict[str, Any]
    pr_url: str
    publish: dict[str, Any]
    result: str
    error: str


def _ensure_ssl_certs() -> None:
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception:
        ca = certifi.where()
        os.environ["SSL_CERT_FILE"] = ca
        os.environ["REQUESTS_CA_BUNDLE"] = ca


def _repo_root() -> Path:
    override = (
        getattr(settings, "ARCHITECT_REPO_PATH", None)
        or os.environ.get("ARCHITECT_REPO_PATH", "")
        or os.environ.get("FRONTEND_BUILDER_REPO_PATH", "")
    ).strip()
    if override:
        return Path(override).resolve()
    return Path(__file__).resolve().parents[2]


def _normalize_path(path: str) -> str:
    rel = path.replace("\\", "/").strip()
    while rel.startswith("./"):
        rel = rel[2:]
    return rel


def _path_is_allowed(rel: str) -> bool:
    rel = _normalize_path(rel)
    if not rel or ".." in rel.split("/"):
        return False
    if rel.startswith("/") or (len(rel) > 1 and rel[1] == ":"):
        return False
    for pattern in ALLOWED_PATH_PATTERNS:
        if fnmatch.fnmatch(rel, pattern):
            return True
        # Also allow exact directory prefix matches like templates/foo.html
        # when pattern is templates/**
        if pattern.endswith("/**"):
            prefix = pattern[:-3]
            if rel == prefix or rel.startswith(prefix + "/"):
                return True
    return False


def _count_changed_lines(old: str, new: str) -> int:
    old_lines = old.splitlines()
    new_lines = new.splitlines()
    diff = list(difflib.unified_diff(old_lines, new_lines, lineterm="", n=0))
    return sum(
        1
        for line in diff
        if (line.startswith("+") or line.startswith("-"))
        and not line.startswith("+++")
        and not line.startswith("---")
    )


def _read_file_text(root: Path, rel: str) -> str:
    path = root / rel
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")


def _call_gemini_rest(
    prompt: str,
    model_name: str,
    api_key: str,
    *,
    json_mode: bool = False,
) -> str:
    _ensure_ssl_certs()
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model_name}:generateContent?key={api_key}"
    )
    gen_cfg: dict[str, Any] = {"temperature": 0.2}
    if json_mode:
        gen_cfg["responseMimeType"] = "application/json"
    with httpx.Client(timeout=120.0) as client:
        resp = client.post(
            url,
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": gen_cfg,
            },
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text[:500]}")
        data = resp.json()
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"Unexpected Gemini response: {data!r}"[:500]) from exc
    text = (text or "").strip()
    if not text:
        raise RuntimeError("Gemini returned an empty response")
    return text


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError as first_err:
        try:
            data, _ = json.JSONDecoder().raw_decode(text[text.find("{") :])
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            raise RuntimeError(
                f"LLM plan did not contain JSON object: {first_err}"
            ) from first_err
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            snippet = match.group(0)[max(0, exc.pos - 80) : exc.pos + 80]
            raise RuntimeError(
                f"LLM plan JSON parse failed at pos {exc.pos}: {exc.msg}; "
                f"near: {snippet!r}"
            ) from exc
        if not isinstance(data, dict):
            raise RuntimeError("LLM plan JSON is not an object")
        return data
    raise RuntimeError("LLM plan JSON is not an object")


def _normalize_plan_files(files: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in files or []:
        if not isinstance(item, dict):
            continue
        entry = dict(item)
        if not isinstance(entry.get("content"), str) and isinstance(
            entry.get("lines"), list
        ):
            entry["content"] = "\n".join(str(x) for x in entry["lines"])
            if entry["content"] and not entry["content"].endswith("\n"):
                entry["content"] += "\n"
        out.append(entry)
    return out


def _github_token() -> str:
    token = (os.environ.get("GITHUB_TOKEN") or "").strip()
    if not token:
        raise RuntimeError("GITHUB_TOKEN env var NAME is missing (value not logged)")
    return token


def _github_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "olife1-frontend-builder",
    }


def _run_git(
    args: list[str],
    *,
    cwd: Path,
    check: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    if env:
        full_env.update(env)
    full_env.setdefault("GIT_TERMINAL_PROMPT", "0")
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=full_env,
        check=False,
    )
    if check and proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:2000]
        raise RuntimeError(f"git {' '.join(args)} failed: {err}")
    return proc


def validate_diff(
    files: list[dict[str, Any]],
    *,
    repo_root: Path,
) -> dict[str, Any]:
    """HARDCODED whitelist checks — runs AFTER plan, BEFORE any writes."""
    files_rejected: list[str] = []
    if not isinstance(files, list) or not files:
        return {
            "ok": False,
            "reason": "plan.files must be a non-empty list",
            "files_rejected": [],
            "lines_changed": 0,
            "files_changed": [],
        }
    if len(files) > MAX_FILES_PER_JOB:
        return {
            "ok": False,
            "reason": f"Too many files ({len(files)} > {MAX_FILES_PER_JOB})",
            "files_rejected": [],
            "lines_changed": 0,
            "files_changed": [],
        }

    total_lines = 0
    changed: list[str] = []
    for item in files:
        if not isinstance(item, dict):
            return {
                "ok": False,
                "reason": "each files[] entry must be an object",
                "files_rejected": files_rejected,
                "lines_changed": total_lines,
                "files_changed": changed,
            }
        rel = _normalize_path(str(item.get("path") or ""))
        action = str(item.get("action") or "").strip().lower()
        content = item.get("content")
        if content is None or not isinstance(content, str):
            return {
                "ok": False,
                "reason": f"Missing string content for {rel or '<empty>'}",
                "files_rejected": files_rejected,
                "lines_changed": total_lines,
                "files_changed": changed,
            }
        if action not in ("create", "modify"):
            return {
                "ok": False,
                "reason": f"Invalid action for {rel}: {action!r}",
                "files_rejected": files_rejected,
                "lines_changed": total_lines,
                "files_changed": changed,
            }
        if not rel or ".." in Path(rel).parts or ".." in rel:
            files_rejected.append(rel or "<empty>")
            return {
                "ok": False,
                "reason": f"Path traversal or empty path refused: {rel!r}",
                "files_rejected": files_rejected,
                "lines_changed": total_lines,
                "files_changed": changed,
            }
        try:
            resolved = (repo_root / rel).resolve()
            if not str(resolved).startswith(str(repo_root.resolve())):
                files_rejected.append(rel)
                return {
                    "ok": False,
                    "reason": f"Path outside repo root refused: {rel}",
                    "files_rejected": files_rejected,
                    "lines_changed": total_lines,
                    "files_changed": changed,
                }
        except OSError:
            files_rejected.append(rel)
            return {
                "ok": False,
                "reason": f"Unresolvable path refused: {rel}",
                "files_rejected": files_rejected,
                "lines_changed": total_lines,
                "files_changed": changed,
            }

        if not _path_is_allowed(rel):
            files_rejected.append(rel)
            return {
                "ok": False,
                "reason": (
                    f"Path outside whitelist refused: {rel} "
                    f"(ALLOWED_PATH_PATTERNS={ALLOWED_PATH_PATTERNS})"
                ),
                "files_rejected": files_rejected,
                "lines_changed": total_lines,
                "files_changed": changed,
            }

        old = _read_file_text(repo_root, rel)
        if action == "create" and (repo_root / rel).is_file():
            return {
                "ok": False,
                "reason": f"create requested but file exists: {rel}",
                "files_rejected": files_rejected,
                "lines_changed": total_lines,
                "files_changed": changed,
            }
        total_lines += _count_changed_lines(old, content)
        changed.append(rel)

    if total_lines > MAX_LINES_CHANGED:
        return {
            "ok": False,
            "reason": (
                f"Diff too large ({total_lines} lines > {MAX_LINES_CHANGED})"
            ),
            "files_rejected": files_rejected,
            "lines_changed": total_lines,
            "files_changed": changed,
        }

    return {
        "ok": True,
        "reason": "",
        "files_rejected": [],
        "lines_changed": total_lines,
        "files_changed": changed,
    }


def plan(state: FrontendBuilderState) -> FrontendBuilderState:
    """Node 1: LLM structured plan (Gemini REST / httpx only)."""
    api_key = getattr(settings, "GEMINI_API_KEY", "") or os.environ.get(
        "GEMINI_API_KEY", ""
    )
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    model_name = getattr(settings, "GEMINI_MODEL", None) or os.environ.get(
        "GEMINI_MODEL", "gemini-3.5-flash"
    )
    if not (model_name or "").strip():
        raise RuntimeError("GEMINI_MODEL env var NAME is missing")

    command = (state.get("command") or "").strip()
    if not command:
        raise ValueError("FrontendBuilder command is empty")

    root = _repo_root()
    context_files = [
        "templates/base.html",
        "templates/partials/header.html",
        "templates/partials/footer.html",
        "static/css/site.css",
        "static/js/site.js",
    ]
    context_blobs = []
    for rel in context_files:
        text = _read_file_text(root, rel)
        if text:
            # Cap very large CSS/JS context
            clipped = text if len(text) < 12000 else text[:12000] + "\n/* …truncated… */\n"
            context_blobs.append(f"### {rel}\n```\n{clipped}\n```")

    prompt = (
        "You are FrontendBuilder for the olife1 Django monorepo.\n"
        "Return ONE JSON object (no markdown) with shape:\n"
        '{"files":[{"path":"templates/...","action":"create|modify",'
        '"lines":["line1","line2"]}],"summary":"<short>"}\n'
        "Prefer `lines` (array of full file lines) over a single `content` "
        "string.\n"
        "OR on refusal (task needs non-frontend files):\n"
        '{"error":"<reason>","files":[],"files_rejected":["path/outside"]}\n\n'
        "HARD RULES:\n"
        f"- You may ONLY touch paths matching: "
        f"{json.dumps(ALLOWED_PATH_PATTERNS)}\n"
        "- Refuse any task needing .py, config/, migrations, agents/, .env, "
        "Procfile, Dockerfile, requirements, sitepages/*.py.\n"
        "- Max 5 files. Minimal diffs. Provide FULL file for every "
        "create/modify.\n"
        "- Never touch main/prod. Base branch is staging.\n\n"
        f"TASK:\n{command}\n\n"
        "CURRENT REPO CONTEXT:\n"
        + "\n\n".join(context_blobs)
    )
    raw = _call_gemini_rest(
        prompt, model_name.strip(), api_key, json_mode=True
    )
    try:
        data = _extract_json(raw)
    except RuntimeError as parse_err:
        repair = _call_gemini_rest(
            "Fix this into valid JSON only (same schema). No markdown.\n\n"
            f"PARSE_ERROR: {parse_err}\n\nBROKEN:\n{raw[:12000]}",
            model_name.strip(),
            api_key,
            json_mode=True,
        )
        data = _extract_json(repair)

    rejected = [
        _normalize_path(str(p))
        for p in (data.get("files_rejected") or [])
        if str(p).strip()
    ]
    if data.get("error"):
        return {
            "plan": {
                "files": [],
                "summary": "",
                "error": str(data["error"]),
                "files_rejected": rejected,
            }
        }
    files = _normalize_plan_files(data.get("files") or [])
    summary = str(data.get("summary") or "").strip()
    return {
        "plan": {
            "files": files,
            "summary": summary,
            "error": None,
            "files_rejected": rejected,
        }
    }


def validate(state: FrontendBuilderState) -> FrontendBuilderState:
    """Node 2: hardcoded whitelist validate BEFORE any writes."""
    plan_data = state.get("plan") or {}
    if plan_data.get("error"):
        rejected = list(plan_data.get("files_rejected") or [])
        # Heuristic: surface common forbidden targets from the command text
        cmd = (state.get("command") or "").replace("\\", "/")
        for hint in (
            "sitepages/models.py",
            "sitepages/views.py",
            "sitepages/urls.py",
            "config/settings.py",
            "config/urls.py",
        ):
            if hint in cmd and hint not in rejected:
                rejected.append(hint)
        return {
            "validation": {
                "ok": False,
                "reason": f"LLM refused: {plan_data['error']}",
                "files_rejected": rejected,
                "lines_changed": 0,
                "files_changed": [],
            }
        }
    result = validate_diff(plan_data.get("files") or [], repo_root=_repo_root())
    # Merge any plan-level rejected hints
    extra = list(plan_data.get("files_rejected") or [])
    if extra:
        merged = list(dict.fromkeys([*(result.get("files_rejected") or []), *extra]))
        result = {**result, "files_rejected": merged}
    return {"validation": result}


def _clone_staging(work: Path, token: str) -> None:
    remote = (
        f"https://x-access-token:{quote(token, safe='')}"
        f"@github.com/{GITHUB_OWNER}/{GITHUB_REPO}.git"
    )
    proc = subprocess.run(
        [
            "git",
            "clone",
            "--depth",
            "1",
            "--branch",
            BASE_BRANCH,
            "--single-branch",
            remote,
            str(work),
        ],
        capture_output=True,
        text=True,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        check=False,
    )
    if proc.returncode != 0:
        err = ((proc.stderr or proc.stdout or "").strip()).replace(token, "***")
        raise RuntimeError(f"git clone staging failed: {err[:2000]}")


def apply(state: FrontendBuilderState) -> FrontendBuilderState:
    """Node 3: clone staging, branch agent/frontend/<job_uuid>, write files."""
    validation = state.get("validation") or {}
    if not validation.get("ok"):
        return {}

    job_id = (state.get("job_id") or "").strip()
    if not job_id:
        raise RuntimeError("job_id required for branch name")
    branch = f"{BRANCH_PREFIX}{job_id}"
    plan_data = state.get("plan") or {}
    files = plan_data.get("files") or []
    token = _github_token()

    parent = Path(tempfile.mkdtemp(prefix="fb-clone-"))
    work = parent / "repo"
    try:
        _clone_staging(work, token)
        _run_git(["checkout", "-B", branch], cwd=work)
        written: list[str] = []
        for item in files:
            rel = _normalize_path(str(item["path"]))
            content = item["content"]
            if not content.endswith("\n"):
                content += "\n"
            target = work / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            written.append(rel)
        return {
            "work_dir": str(work),
            "branch": branch,
            "files_changed": written,
        }
    except Exception:
        shutil.rmtree(parent, ignore_errors=True)
        raise


def verify(state: FrontendBuilderState) -> FrontendBuilderState:
    """Node 4: python manage.py check."""
    validation = state.get("validation") or {}
    if not validation.get("ok"):
        return {}
    work = Path(state.get("work_dir") or "")
    if not work.is_dir():
        return {"django_check": {"ok": False, "output": "work_dir missing"}}

    env = os.environ.copy()
    env.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    proc = subprocess.run(
        [os.environ.get("PYTHON", "python"), "manage.py", "check"],
        cwd=str(work),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return {
        "django_check": {
            "ok": proc.returncode == 0,
            "output": out[:8000],
            "returncode": proc.returncode,
        }
    }


def _ensure_label(client: httpx.Client, token: str) -> None:
    base = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
    headers = _github_headers(token)
    resp = client.get(f"{base}/labels/{quote(AGENT_LABEL)}", headers=headers)
    if resp.status_code == 200:
        return
    if resp.status_code == 404:
        create = client.post(
            f"{base}/labels",
            headers=headers,
            json={
                "name": AGENT_LABEL,
                "color": "5319e7",
                "description": "Opened by an Olife agent; needs owner review",
            },
        )
        if create.status_code not in (200, 201):
            raise RuntimeError(
                f"Failed to create label {AGENT_LABEL}: "
                f"{create.status_code} {create.text[:300]}"
            )
        return
    raise RuntimeError(f"Label check failed: {resp.status_code} {resp.text[:300]}")


def publish(state: FrontendBuilderState) -> FrontendBuilderState:
    """Node 5: single commit, push, open PR + label. Never merge."""
    validation = state.get("validation") or {}
    check = state.get("django_check") or {}
    if not validation.get("ok") or not check.get("ok"):
        return {}

    token = _github_token()
    work = Path(state["work_dir"])
    branch = state["branch"]
    plan_data = state.get("plan") or {}
    summary = (plan_data.get("summary") or "frontend change").strip()
    short = summary[:72].rstrip(".")
    files = state.get("files_changed") or []
    lines = int((validation.get("lines_changed") or 0))

    author_name = os.environ.get("GIT_AUTHOR_NAME", "Olife Agent")
    author_email = os.environ.get("GIT_AUTHOR_EMAIL", "agent@olife1.com")
    git_env = {
        "GIT_AUTHOR_NAME": author_name,
        "GIT_AUTHOR_EMAIL": author_email,
        "GIT_COMMITTER_NAME": author_name,
        "GIT_COMMITTER_EMAIL": author_email,
    }

    _run_git(["add", "-A"], cwd=work)
    status = _run_git(["status", "--porcelain"], cwd=work)
    if not (status.stdout or "").strip():
        raise RuntimeError("No changes to commit after apply")

    msg = f"agent/frontend: {short}"
    _run_git(["commit", "-m", msg], cwd=work, env=git_env)

    remote = (
        f"https://x-access-token:{quote(token, safe='')}"
        f"@github.com/{GITHUB_OWNER}/{GITHUB_REPO}.git"
    )
    if branch == "main" or branch.startswith("main/"):
        raise RuntimeError("Refusing to push main")
    if not branch.startswith(BRANCH_PREFIX):
        raise RuntimeError(f"Refusing unexpected branch name: {branch}")
    push = subprocess.run(
        ["git", "push", "-u", remote, f"HEAD:refs/heads/{branch}"],
        cwd=str(work),
        capture_output=True,
        text=True,
        env={**os.environ, **git_env, "GIT_TERMINAL_PROMPT": "0"},
        check=False,
    )
    if push.returncode != 0:
        err = (push.stderr or push.stdout or "").strip().replace(token, "***")
        raise RuntimeError(
            "git push failed (GITHUB_TOKEN needs Contents: Read and write "
            f"on Dolphe98/olife1): {err[:1500]}"
        )

    body = (
        "## Agent-generated PR (FrontendBuilder)\n\n"
        f"{summary}\n\n"
        f"**Branch:** `{branch}`\n"
        f"**Files:** {', '.join(f'`{f}`' for f in files)}\n"
        f"**Lines changed (approx):** {lines}\n\n"
        "### Owner checklist\n"
        "- [ ] Review diff carefully (agent-generated)\n"
        "- [ ] Confirm only templates/static touched\n"
        "- [ ] Merge manually only when satisfied\n"
        "- [ ] Do not auto-merge\n"
    )

    _ensure_ssl_certs()
    with httpx.Client(timeout=60.0) as client:
        headers = _github_headers(token)
        _ensure_label(client, token)
        pr_resp = client.post(
            f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/pulls",
            headers=headers,
            json={
                "title": f"agent/frontend: {short}",
                "head": branch,
                "base": BASE_BRANCH,
                "body": body,
            },
        )
        if pr_resp.status_code not in (200, 201):
            raise RuntimeError(
                "Open PR failed (GITHUB_TOKEN needs Pull requests: Read and write "
                f"on Dolphe98/olife1): {pr_resp.status_code} {pr_resp.text[:500]}"
            )
        pr = pr_resp.json()
        pr_url = pr.get("html_url") or ""
        pr_number = pr.get("number")
        if pr_number:
            lab = client.post(
                f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
                f"/issues/{pr_number}/labels",
                headers=headers,
                json={"labels": [AGENT_LABEL]},
            )
            if lab.status_code not in (200, 201):
                raise RuntimeError(
                    f"Label PR failed: {lab.status_code} {lab.text[:300]}"
                )

    try:
        parent = work.parent if work.name == "repo" else work
        shutil.rmtree(parent, ignore_errors=True)
    except Exception:
        shutil.rmtree(work, ignore_errors=True)

    return {
        "pr_url": pr_url,
        "publish": {
            "ok": True,
            "pr_url": pr_url,
            "diff_summary": {
                "files": files,
                "lines_changed": lines,
                "summary": summary,
            },
        },
        "work_dir": "",
    }


def finalize(state: FrontendBuilderState) -> FrontendBuilderState:
    """Node 6: JSON into AgentJob.result."""
    validation = state.get("validation") or {}
    check = state.get("django_check") or {}
    plan_data = state.get("plan") or {}
    publish_data = state.get("publish") or {}
    branch = state.get("branch") or (
        f"{BRANCH_PREFIX}{state.get('job_id') or 'unknown'}"
    )

    files_changed = list(
        state.get("files_changed") or validation.get("files_changed") or []
    )
    rejected = list(validation.get("files_rejected") or [])
    lines = int(validation.get("lines_changed") or 0)
    summary = (plan_data.get("summary") or "").strip()

    ok = bool(
        validation.get("ok")
        and check.get("ok")
        and publish_data.get("ok")
        and state.get("pr_url")
    )
    reason = ""
    if not validation.get("ok"):
        reason = validation.get("reason") or "validation failed"
    elif check and not check.get("ok"):
        reason = (
            "manage.py check failed:\n" + str(check.get("output") or "")
        )[:4000]
    elif not publish_data.get("ok") and validation.get("ok") and check.get("ok"):
        reason = state.get("error") or "publish did not complete"
    elif not ok:
        reason = state.get("error") or "frontend_builder incomplete"

    payload = empty_frontend_builder_result(
        ok=ok,
        pr_url=state.get("pr_url"),
        branch=branch,
        diff_summary={
            "files": files_changed,
            "lines_changed": lines,
            "summary": summary,
        },
        files_changed=files_changed,
        files_rejected=rejected,
        django_check={
            "ok": bool(check.get("ok")),
            "output": str(check.get("output") or ""),
        },
        reason=reason if not ok else "",
    )
    result = dumps_frontend_builder_result(payload)

    work = state.get("work_dir") or ""
    if work and Path(work).is_dir():
        parent = Path(work).parent if Path(work).name == "repo" else Path(work)
        shutil.rmtree(parent, ignore_errors=True)

    out: FrontendBuilderState = {"result": result}
    if not ok:
        out["error"] = reason or "frontend_builder failed"
    return out


def _route_after_validate(state: FrontendBuilderState) -> str:
    if (state.get("validation") or {}).get("ok"):
        return "apply"
    return "finalize"


def _route_after_verify(state: FrontendBuilderState) -> str:
    if (state.get("django_check") or {}).get("ok"):
        return "publish"
    return "finalize"


def build_graph(checkpointer: PostgresSaver):
    builder = StateGraph(FrontendBuilderState)
    builder.add_node("plan", plan)
    builder.add_node("validate", validate)
    builder.add_node("apply", apply)
    builder.add_node("verify", verify)
    builder.add_node("publish", publish)
    builder.add_node("finalize", finalize)
    builder.add_edge(START, "plan")
    builder.add_edge("plan", "validate")
    builder.add_conditional_edges(
        "validate",
        _route_after_validate,
        {"apply": "apply", "finalize": "finalize"},
    )
    builder.add_edge("apply", "verify")
    builder.add_conditional_edges(
        "verify",
        _route_after_verify,
        {"publish": "publish", "finalize": "finalize"},
    )
    builder.add_edge("publish", "finalize")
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


def run_frontend_builder(
    command: str, thread_id: str, job_id: str | None = None
) -> str:
    """Invoke FrontendBuilder; returns JSON result. Raises on failure."""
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
    if out.get("error"):
        raise RuntimeError(result or out["error"])
    if not result:
        raise RuntimeError("FrontendBuilder returned empty result")
    return result
