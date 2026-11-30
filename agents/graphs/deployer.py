"""Deployer — merge agent PRs to staging, health-check, rollback (Phase 3E-2).

Never merges to main. Never touches production Railway.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypedDict
from urllib.parse import quote

import certifi
import httpx
from django.conf import settings
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph

from agents.lib.llm import GeminiError, call_gemini


def _ensure_ssl_certs() -> None:
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception:
        ca = certifi.where()
        os.environ.setdefault("SSL_CERT_FILE", ca)
        os.environ.setdefault("REQUESTS_CA_BUNDLE", ca)


_ensure_ssl_certs()

GITHUB_OWNER = "Dolphe98"
GITHUB_REPO = "olife1"
AGENT_LABEL = "agent-generated"
BASE_BRANCH = "staging"

STAGING_HOSTS = [
    "https://web-staging-12855354.up.railway.app",
    "https://web-staging-bae4f471.up.railway.app",
]

# Optional Railway GraphQL (env). Hardcoded project IDs for staging web.
RAILWAY_PROJECT_ID = os.environ.get(
    "RAILWAY_PROJECT_ID", "3d5b2d91-3471-4808-9fa0-a06074029af2"
)
RAILWAY_STAGING_ENV_ID = os.environ.get(
    "RAILWAY_STAGING_ENV_ID", "9629d9a5-a285-4bdf-97da-d5a526f01b97"
)
RAILWAY_WEB_SERVICE_ID = os.environ.get(
    "RAILWAY_WEB_SERVICE_ID", "10b1c4b6-5644-4571-abcc-420995881e5a"
)

FORBIDDEN_DIFF_PATTERNS = [
    "config/settings.py",
    "config/urls.py",
    ".env",
    ".env.*",
    "Procfile",
    "Dockerfile",
    "requirements.txt",
    ".github/**",
    "sitepages/migrations/**",
    "agents/migrations/**",
    "agents/lib/**",
    "agents/lib/*",
]

DEPLOY_WAIT_SEC = 5 * 60
DEPLOY_POLL_SEC = 15
HEALTH_WINDOW_SEC = 60


class DeployerState(TypedDict, total=False):
    command: str
    job_id: str
    mode: str
    target: str
    validation: dict[str, Any]
    pr: dict[str, Any]
    merge_sha: str
    revert_sha: str
    deploy: dict[str, Any]
    health: dict[str, Any]
    rolled_back: bool
    summary: str
    audit_path: str
    result: str
    error: str
    job_status: str


def _github_token() -> str:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        token = getattr(settings, "GITHUB_TOKEN", "") or ""
    if not token:
        raise RuntimeError("GITHUB_TOKEN not set")
    return token


def _gh_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "olife-deployer",
    }


def _path_forbidden(path: str) -> bool:
    rel = path.replace("\\", "/").lstrip("./")
    for pat in FORBIDDEN_DIFF_PATTERNS:
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel, pat.rstrip("/")):
            return True
        # exact match helpers
        if rel == pat.rstrip("*").rstrip("/"):
            return True
    if rel.startswith("agents/lib/") or rel == "agents/lib":
        return True
    if "/migrations/" in rel and rel.endswith(".py"):
        return True
    return False


def route(state: DeployerState) -> DeployerState:
    command = (state.get("command") or "").strip()
    lower = command.lower()
    if lower.startswith("deploy:"):
        target = command.split(":", 1)[1].strip()
        if not target:
            return {
                "mode": "FAIL",
                "error": "deploy: requires PR number",
                "job_status": "FAILED",
            }
        return {"mode": "DEPLOY", "target": target, "error": ""}
    if lower.startswith("rollback:"):
        target = command.split(":", 1)[1].strip()
        if not target:
            return {
                "mode": "FAIL",
                "error": "rollback: requires PR number or merge sha",
                "job_status": "FAILED",
            }
        return {"mode": "ROLLBACK", "target": target, "error": ""}
    if lower.startswith("status:"):
        target = command.split(":", 1)[1].strip()
        if not target:
            return {
                "mode": "FAIL",
                "error": "status: requires PR number",
                "job_status": "FAILED",
            }
        return {"mode": "STATUS", "target": target, "error": ""}
    return {
        "mode": "FAIL",
        "error": "unknown mode: use deploy: / rollback: / status:",
        "job_status": "FAILED",
    }


def _fetch_pr(token: str, pr_number: int) -> dict[str, Any]:
    url = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/pulls/{pr_number}"
    with httpx.Client(timeout=60.0) as client:
        resp = client.get(url, headers=_gh_headers(token))
        if resp.status_code == 404:
            raise RuntimeError("PR not found")
        if resp.status_code >= 400:
            raise RuntimeError(f"GitHub PR fetch failed: HTTP {resp.status_code}")
        return resp.json()


def _fetch_pr_files(token: str, pr_number: int) -> list[str]:
    url = (
        f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
        f"/pulls/{pr_number}/files?per_page=100"
    )
    files: list[str] = []
    with httpx.Client(timeout=60.0) as client:
        resp = client.get(url, headers=_gh_headers(token))
        if resp.status_code >= 400:
            raise RuntimeError(f"GitHub PR files failed: HTTP {resp.status_code}")
        for item in resp.json():
            files.append(item.get("filename") or "")
    return [f for f in files if f]


def _validate_pr_number(token: str, target: str) -> dict[str, Any]:
    try:
        pr_number = int(str(target).strip().lstrip("#"))
    except ValueError as exc:
        raise RuntimeError("PR number must be an integer") from exc

    pr = _fetch_pr(token, pr_number)
    reasons: list[str] = []

    if pr.get("draft"):
        reasons.append("PR is draft")
    state = (pr.get("state") or "").lower()
    if state != "open":
        reasons.append(f"PR is not OPEN (state={state})")
    base_ref = ((pr.get("base") or {}).get("ref") or "").strip()
    if base_ref != BASE_BRANCH:
        reasons.append(f"base is not staging (base={base_ref or '?'})")
    head_ref = ((pr.get("head") or {}).get("ref") or "").strip()
    if not head_ref.startswith("agent/"):
        reasons.append(f"head branch must start with agent/ (head={head_ref or '?'})")
    labels = [str(x.get("name") or "") for x in (pr.get("labels") or [])]
    if AGENT_LABEL not in labels:
        reasons.append(f"missing label '{AGENT_LABEL}'")
    if pr.get("mergeable") is False:
        reasons.append("PR has merge conflicts (mergeable=false)")

    files = _fetch_pr_files(token, pr_number)
    bad = [f for f in files if _path_forbidden(f)]
    if bad:
        reasons.append(f"forbidden paths in diff: {', '.join(bad[:10])}")

    ok = not reasons
    return {
        "ok": ok,
        "reasons": reasons,
        "reason": "; ".join(reasons) if reasons else "",
        "pr_number": pr_number,
        "base": base_ref,
        "head": head_ref,
        "labels": labels,
        "files": files,
        "title": pr.get("title") or "",
        "html_url": pr.get("html_url") or "",
        "mergeable": pr.get("mergeable"),
        "merge_commit_sha": pr.get("merge_commit_sha"),
    }


def validate(state: DeployerState) -> DeployerState:
    mode = state.get("mode") or "FAIL"
    if mode == "FAIL":
        return {
            "validation": {"ok": False, "reason": state.get("error") or "route failed"},
            "job_status": "FAILED",
        }
    token = _github_token()
    target = (state.get("target") or "").strip()

    if mode == "ROLLBACK" and re.fullmatch(r"[0-9a-fA-F]{7,40}", target):
        # sha-only rollback skips PR validation
        return {
            "validation": {
                "ok": True,
                "reason": "",
                "rollback_sha": target,
                "pr_number": None,
            },
            "pr": {"merge_commit_sha": target},
        }

    if mode == "ROLLBACK":
        # Resolve merge sha from a (possibly already-merged) PR; skip OPEN checks.
        try:
            pr_number = int(str(target).strip().lstrip("#"))
            pr = _fetch_pr(token, pr_number)
            sha = (pr.get("merge_commit_sha") or "").strip()
            if not sha:
                raise RuntimeError(
                    f"PR #{pr_number} has no merge_commit_sha (not merged?)"
                )
            base_ref = ((pr.get("base") or {}).get("ref") or "").strip()
            if base_ref != BASE_BRANCH:
                raise RuntimeError(f"base is not staging (base={base_ref or '?'})")
            report = {
                "ok": True,
                "reason": "",
                "pr_number": pr_number,
                "rollback_sha": sha,
                "base": base_ref,
                "title": pr.get("title") or "",
                "files": _fetch_pr_files(token, pr_number),
            }
            return {
                "validation": report,
                "pr": report,
                "merge_sha": sha,
            }
        except RuntimeError as exc:
            return {
                "validation": {"ok": False, "reason": str(exc)},
                "error": str(exc),
                "job_status": "FAILED",
            }

    try:
        report = _validate_pr_number(token, target)
    except RuntimeError as exc:
        return {
            "validation": {"ok": False, "reason": str(exc)},
            "error": str(exc),
            "job_status": "FAILED",
        }

    if mode == "STATUS":
        return {"validation": report, "pr": report}

    if not report.get("ok"):
        return {
            "validation": report,
            "error": report.get("reason") or "validation failed",
            "job_status": "FAILED",
        }
    return {"validation": report, "pr": report}


def merge_pr(state: DeployerState) -> DeployerState:
    if state.get("mode") != "DEPLOY":
        return {}
    if not (state.get("validation") or {}).get("ok"):
        return {}

    token = _github_token()
    pr_number = int((state.get("validation") or {})["pr_number"])
    url = (
        f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
        f"/pulls/{pr_number}/merge"
    )
    with httpx.Client(timeout=60.0) as client:
        resp = client.put(
            url,
            headers=_gh_headers(token),
            json={
                "merge_method": "merge",
                "commit_title": f"Merge pull request #{pr_number}",
            },
        )
        if resp.status_code not in (200, 201):
            raise RuntimeError(
                f"merge failed: HTTP {resp.status_code} {resp.text[:500]}"
            )
        data = resp.json()
    sha = (data.get("sha") or "").strip()
    if not sha:
        raise RuntimeError("merge succeeded but no sha returned")
    # Hard guard: never operate on main tip
    if _branch_tip(token, "main") == sha:
        raise RuntimeError("refusing: merge sha unexpectedly matches main tip")
    return {"merge_sha": sha}


def _branch_tip(token: str, branch: str) -> str:
    url = (
        f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
        f"/git/ref/heads/{branch}"
    )
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(url, headers=_gh_headers(token))
        if resp.status_code >= 400:
            return ""
        return ((resp.json().get("object") or {}).get("sha") or "").strip()


def _railway_token() -> str:
    return (
        os.environ.get("RAILWAY_TOKEN")
        or os.environ.get("RAILWAY_API_TOKEN")
        or ""
    ).strip()


def _railway_latest_web_deploy() -> dict[str, Any] | None:
    token = _railway_token()
    if not token:
        return None
    query = """
    query($projectId: String!, $environmentId: String!, $serviceId: String!) {
      deployments(
        first: 1
        input: {
          projectId: $projectId
          environmentId: $environmentId
          serviceId: $serviceId
        }
      ) {
        edges {
          node {
            id
            status
            createdAt
            meta
          }
        }
      }
    }
    """
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(
            "https://backboard.railway.com/graphql/v2",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "query": query,
                "variables": {
                    "projectId": RAILWAY_PROJECT_ID,
                    "environmentId": RAILWAY_STAGING_ENV_ID,
                    "serviceId": RAILWAY_WEB_SERVICE_ID,
                },
            },
        )
        if resp.status_code >= 400:
            return None
        data = resp.json()
    edges = (
        ((data.get("data") or {}).get("deployments") or {}).get("edges") or []
    )
    if not edges:
        return None
    return edges[0].get("node") or {}


def wait_deploy(state: DeployerState) -> DeployerState:
    mode = state.get("mode")
    if mode not in ("DEPLOY", "ROLLBACK"):
        return {}

    token = _github_token()
    # ROLLBACK must wait for revert tip; merge_sha is still set from the original PR.
    if mode == "ROLLBACK":
        expected = (state.get("revert_sha") or "").strip()
    else:
        expected = (state.get("merge_sha") or "").strip()
    if not expected:
        expected = _branch_tip(token, BASE_BRANCH)
    short = expected[:7]
    started = time.monotonic()
    last: dict[str, Any] = {"method": "ping+github", "short": short}

    while time.monotonic() - started < DEPLOY_WAIT_SEC:
        tip = _branch_tip(token, BASE_BRANCH)
        tip_short = tip[:7]
        railway = _railway_latest_web_deploy()
        ping_ok = True
        ping_bodies: dict[str, Any] = {}
        for host in STAGING_HOSTS:
            try:
                with httpx.Client(timeout=20.0, follow_redirects=False) as client:
                    r = client.get(f"{host}/ping/")
                    ping_bodies[host] = {"status": r.status_code, "body": r.text[:200]}
                    if r.status_code != 200:
                        ping_ok = False
                        continue
                    data = r.json()
                    if str(data.get("pong") or "") != tip_short:
                        ping_ok = False
            except Exception as exc:
                ping_ok = False
                ping_bodies[host] = {"error": str(exc)[:200]}

        last = {
            "tip": tip,
            "short": tip_short,
            "expected_short": short,
            "ping": ping_bodies,
            "railway": railway,
            "elapsed_sec": int(time.monotonic() - started),
        }

        tip_matches = tip_short == short or (not short)
        railway_ok = True
        if railway is not None:
            railway_ok = str(railway.get("status") or "").upper() == "SUCCESS"

        if tip_matches and ping_ok and railway_ok:
            return {
                "deploy": {
                    "ok": True,
                    "sha": tip,
                    "short": tip_short,
                    "duration_sec": int(time.monotonic() - started),
                    "detail": last,
                }
            }

        time.sleep(DEPLOY_POLL_SEC)

    return {
        "deploy": {
            "ok": False,
            "sha": _branch_tip(token, BASE_BRANCH),
            "duration_sec": int(time.monotonic() - started),
            "detail": last,
            "error": "deploy wait timed out (max 5 min)",
        },
        "error": "deploy wait timed out (max 5 min)",
    }


def _check_host(host: str, expected_short: str) -> dict[str, Any]:
    out: dict[str, Any] = {"host": host, "checks": {}}
    with httpx.Client(timeout=25.0, follow_redirects=False) as client:
        # healthz
        try:
            r = client.get(f"{host}/healthz")
            body = r.text
            ok = r.status_code == 200 and '"status"' in body and "ok" in body
            out["checks"]["healthz"] = {
                "ok": ok,
                "status": r.status_code,
                "body": body[:120],
            }
        except Exception as exc:
            out["checks"]["healthz"] = {"ok": False, "error": str(exc)[:200]}

        # ping
        try:
            r = client.get(f"{host}/ping/")
            ok = False
            pong = ""
            if r.status_code == 200:
                try:
                    pong = str(r.json().get("pong") or "")
                except Exception:
                    pong = ""
                ok = len(pong) == 7 and pong == expected_short
            out["checks"]["ping"] = {
                "ok": ok,
                "status": r.status_code,
                "pong": pong,
                "expected": expected_short,
            }
        except Exception as exc:
            out["checks"]["ping"] = {"ok": False, "error": str(exc)[:200]}

        # admin bare
        try:
            r = client.get(f"{host}/admin/")
            ok = r.status_code == 302
            out["checks"]["admin"] = {
                "ok": ok,
                "status": r.status_code,
                "location": r.headers.get("location", ""),
            }
        except Exception as exc:
            out["checks"]["admin"] = {"ok": False, "error": str(exc)[:200]}

        # home + css --bg-void
        try:
            r = client.get(f"{host}/")
            html_ok = r.status_code == 200
            css_ok = False
            css_url = ""
            if html_ok:
                m = re.search(
                    r'href="([^"]*css/site\.css[^"]*)"', r.text, re.I
                )
                if m:
                    css_url = m.group(1)
                    if css_url.startswith("/"):
                        css_url = host.rstrip("/") + css_url
                    elif css_url.startswith("http"):
                        pass
                    else:
                        css_url = host.rstrip("/") + "/" + css_url.lstrip("/")
                    c = client.get(css_url)
                    css_ok = c.status_code == 200 and "--bg-void" in c.text
                else:
                    css_ok = "--bg-void" in r.text
            out["checks"]["home_css"] = {
                "ok": html_ok and css_ok,
                "status": r.status_code,
                "css_url": css_url,
                "has_bg_void": css_ok,
            }
        except Exception as exc:
            out["checks"]["home_css"] = {"ok": False, "error": str(exc)[:200]}

    out["ok"] = all(c.get("ok") for c in out["checks"].values())
    return out


def health_check(state: DeployerState) -> DeployerState:
    mode = state.get("mode")
    if mode not in ("DEPLOY", "ROLLBACK"):
        return {}

    token = _github_token()
    tip = _branch_tip(token, BASE_BRANCH)
    short = tip[:7]
    deadline = time.monotonic() + HEALTH_WINDOW_SEC
    last: dict[str, Any] = {}
    while True:
        hosts = [_check_host(h, short) for h in STAGING_HOSTS]
        ok = all(h.get("ok") for h in hosts)
        last = {"ok": ok, "expected_short": short, "hosts": hosts, "tip": tip}
        if ok:
            return {"health": last}
        if time.monotonic() >= deadline:
            return {
                "health": last,
                "error": "health checks failed within 60s of deploy",
            }
        time.sleep(5)


def _git_env(token: str) -> dict[str, str]:
    return {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_AUTHOR_NAME": os.environ.get("GIT_AUTHOR_NAME", "Olife Deployer"),
        "GIT_AUTHOR_EMAIL": os.environ.get(
            "GIT_AUTHOR_EMAIL", "deployer@olife1.com"
        ),
        "GIT_COMMITTER_NAME": os.environ.get(
            "GIT_COMMITTER_NAME", "Olife Deployer"
        ),
        "GIT_COMMITTER_EMAIL": os.environ.get(
            "GIT_COMMITTER_EMAIL", "deployer@olife1.com"
        ),
    }


def _resolve_merge_sha(token: str, target: str) -> str:
    if re.fullmatch(r"[0-9a-fA-F]{7,40}", target.strip()):
        return target.strip()
    pr_number = int(str(target).strip().lstrip("#"))
    pr = _fetch_pr(token, pr_number)
    # Prefer merge commit from a merged PR
    sha = (pr.get("merge_commit_sha") or "").strip()
    if sha and (pr.get("merged") or pr.get("state") == "closed"):
        return sha
    # Fallback: look up from state.merge_sha during auto-rollback
    raise RuntimeError(
        f"could not resolve merge sha for rollback target {target}"
    )


def do_rollback(state: DeployerState) -> DeployerState:
    """Revert a merge commit on staging and push (never main)."""
    token = _github_token()
    target = (state.get("target") or "").strip()
    merge_sha = (state.get("merge_sha") or "").strip()
    if not merge_sha:
        try:
            merge_sha = _resolve_merge_sha(token, target)
        except RuntimeError:
            # auto-rollback after failed health uses merge_sha from deploy
            merge_sha = (state.get("merge_sha") or "").strip()
    if not merge_sha:
        # validation may have stash
        merge_sha = str((state.get("validation") or {}).get("rollback_sha") or "")
    if not merge_sha:
        raise RuntimeError("rollback: missing merge sha")

    # Resolve full sha via GitHub if short
    tip_before = _branch_tip(token, BASE_BRANCH)
    if tip_before.startswith("e5999fe") and False:
        pass  # noop; never special-case main tip

    work = Path(tempfile.mkdtemp(prefix="olife-deployer-"))
    remote = (
        f"https://x-access-token:{quote(token, safe='')}"
        f"@github.com/{GITHUB_OWNER}/{GITHUB_REPO}.git"
    )
    try:
        subprocess.run(
            ["git", "clone", "--branch", BASE_BRANCH, "--single-branch", remote, str(work)],
            check=True,
            capture_output=True,
            text=True,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
        # Safety: ensure we are on staging, not main
        br = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=str(work),
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if br != BASE_BRANCH:
            raise RuntimeError(f"refusing rollback: checked out {br}, not staging")

        rev = subprocess.run(
            ["git", "revert", "-m", "1", merge_sha, "--no-edit"],
            cwd=str(work),
            capture_output=True,
            text=True,
            env=_git_env(token),
            check=False,
        )
        if rev.returncode != 0:
            err = ((rev.stderr or "") + (rev.stdout or "")).replace(token, "***")
            raise RuntimeError(f"git revert failed: {err[:800]}")

        push = subprocess.run(
            ["git", "push", "origin", f"HEAD:refs/heads/{BASE_BRANCH}"],
            cwd=str(work),
            capture_output=True,
            text=True,
            env=_git_env(token),
            check=False,
        )
        if push.returncode != 0:
            err = ((push.stderr or "") + (push.stdout or "")).replace(token, "***")
            raise RuntimeError(f"git push revert failed: {err[:800]}")

        revert_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(work),
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        return {"revert_sha": revert_sha, "rolled_back": True, "merge_sha": merge_sha}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def summarize(state: DeployerState) -> DeployerState:
    if state.get("mode") not in ("DEPLOY", "ROLLBACK"):
        return {}
    if not (state.get("health") or {}).get("ok"):
        return {}
    pr = state.get("pr") or state.get("validation") or {}
    title = pr.get("title") or ""
    files = pr.get("files") or []
    prompt = (
        "Write 2 short sentences summarizing this staging deploy for an audit log. "
        "No hype. Factual only.\n"
        f"mode={state.get('mode')} title={title} files={files} "
        f"merge_sha={state.get('merge_sha')} revert_sha={state.get('revert_sha')}"
    )
    try:
        text = call_gemini(prompt, temperature=0.2, timeout=45.0)
    except GeminiError as exc:
        text = f"(summary unavailable: {exc})"
    return {"summary": text.strip()}


def audit_log(state: DeployerState) -> DeployerState:
    if state.get("mode") not in ("DEPLOY", "ROLLBACK"):
        return {}
    pr_number = (state.get("validation") or {}).get("pr_number") or (
        state.get("pr") or {}
    ).get("pr_number") or "unknown"
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = Path("logs/audit/deploys") / f"{pr_number}_{ts}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    health = state.get("health") or {}
    deploy = state.get("deploy") or {}
    body = [
        f"# Deployer audit — PR {pr_number}",
        "",
        f"- mode: {state.get('mode')}",
        f"- utc: {datetime.now(timezone.utc).isoformat()}",
        f"- merge_sha: {state.get('merge_sha') or ''}",
        f"- revert_sha: {state.get('revert_sha') or ''}",
        f"- rolled_back: {state.get('rolled_back') or False}",
        f"- deploy: {json.dumps(deploy)[:2000]}",
        f"- health_ok: {health.get('ok')}",
        f"- summary: {state.get('summary') or ''}",
        "",
        "## Health detail",
        "```json",
        json.dumps(health, indent=2)[:8000],
        "```",
        "",
    ]
    path.write_text("\n".join(body), encoding="utf-8")
    return {"audit_path": str(path).replace("\\", "/")}


def finalize(state: DeployerState) -> DeployerState:
    mode = state.get("mode") or "FAIL"
    validation = state.get("validation") or {}

    if mode == "FAIL":
        payload = {
            "ok": False,
            "mode": mode,
            "error": state.get("error") or "unknown mode",
            "job_status": "FAILED",
        }
        return {
            "result": json.dumps(payload, indent=2),
            "error": payload["error"],
            "job_status": "FAILED",
        }

    if mode == "STATUS":
        payload = {
            "ok": True,
            "mode": "STATUS",
            "dry_run": True,
            "validation": validation,
            "would_merge": bool(validation.get("ok")),
            "job_status": "SUCCEEDED",
        }
        return {
            "result": json.dumps(payload, indent=2),
            "job_status": "SUCCEEDED",
            "error": "",
        }

    # DEPLOY / ROLLBACK
    health_ok = bool((state.get("health") or {}).get("ok"))
    deploy_ok = bool((state.get("deploy") or {}).get("ok", True))
    if mode == "DEPLOY" and not validation.get("ok"):
        payload = {
            "ok": False,
            "mode": mode,
            "error": validation.get("reason") or state.get("error") or "validation failed",
            "validation": validation,
            "job_status": "FAILED",
        }
        return {
            "result": json.dumps(payload, indent=2),
            "error": payload["error"],
            "job_status": "FAILED",
        }

    success = health_ok and deploy_ok and not (
        mode == "DEPLOY" and state.get("rolled_back") and not health_ok
    )
    # After auto-rollback, job is FAILED (deploy health failed) even if rollback healed
    if mode == "DEPLOY" and state.get("rolled_back"):
        success = False

    if mode == "ROLLBACK":
        success = health_ok and bool(state.get("revert_sha"))

    payload = {
        "ok": success,
        "mode": mode,
        "validation": {
            "ok": validation.get("ok"),
            "reason": validation.get("reason"),
            "pr_number": validation.get("pr_number"),
            "files": validation.get("files"),
        },
        "merge_sha": state.get("merge_sha"),
        "revert_sha": state.get("revert_sha"),
        "rolled_back": state.get("rolled_back") or False,
        "deploy": state.get("deploy"),
        "health": state.get("health"),
        "summary": state.get("summary"),
        "audit_path": state.get("audit_path"),
        "error": state.get("error") or "",
        "job_status": "SUCCEEDED" if success else "FAILED",
    }
    return {
        "result": json.dumps(payload, indent=2),
        "error": "" if success else (payload["error"] or "deployer failed"),
        "job_status": "SUCCEEDED" if success else "FAILED",
    }


def _after_route(state: DeployerState) -> str:
    return "validate"


def _after_validate(state: DeployerState) -> str:
    mode = state.get("mode")
    ok = bool((state.get("validation") or {}).get("ok"))
    if mode == "STATUS":
        return "finalize"
    if mode == "FAIL" or not ok:
        return "finalize"
    if mode == "DEPLOY":
        return "merge"
    if mode == "ROLLBACK":
        return "rollback"
    return "finalize"


def _after_health(state: DeployerState) -> str:
    mode = state.get("mode")
    health_ok = bool((state.get("health") or {}).get("ok"))
    if mode == "DEPLOY" and not health_ok and not state.get("rolled_back"):
        return "rollback"
    if health_ok:
        return "summarize"
    return "finalize"


def _after_rollback(state: DeployerState) -> str:
    # Always wait for deploy after rollback push
    return "wait_after_rollback"


def build_graph(checkpointer: PostgresSaver):
    builder = StateGraph(DeployerState)
    builder.add_node("route", route)
    builder.add_node("validate", validate)
    builder.add_node("merge", merge_pr)
    builder.add_node("wait_deploy", wait_deploy)
    builder.add_node("health_check", health_check)
    builder.add_node("rollback", do_rollback)
    builder.add_node("wait_after_rollback", wait_deploy)
    builder.add_node("health_after_rollback", health_check)
    builder.add_node("summarize", summarize)
    builder.add_node("audit_log", audit_log)
    builder.add_node("finalize", finalize)

    builder.add_edge(START, "route")
    builder.add_edge("route", "validate")
    builder.add_conditional_edges(
        "validate",
        _after_validate,
        {
            "finalize": "finalize",
            "merge": "merge",
            "rollback": "rollback",
        },
    )
    builder.add_edge("merge", "wait_deploy")
    builder.add_edge("wait_deploy", "health_check")
    builder.add_conditional_edges(
        "health_check",
        _after_health,
        {
            "rollback": "rollback",
            "summarize": "summarize",
            "finalize": "finalize",
        },
    )
    builder.add_edge("rollback", "wait_after_rollback")
    builder.add_edge("wait_after_rollback", "health_after_rollback")
    builder.add_edge("health_after_rollback", "summarize")
    builder.add_edge("summarize", "audit_log")
    builder.add_edge("audit_log", "finalize")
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


def run_deployer(
    command: str, thread_id: str, job_id: str | None = None
) -> tuple[str, str]:
    conn = _checkpoint_conn_string()
    with PostgresSaver.from_conn_string(conn) as checkpointer:
        checkpointer.setup()
        graph = build_graph(checkpointer)
        out = graph.invoke(
            {"command": command, "job_id": job_id or thread_id},
            config={"configurable": {"thread_id": thread_id}},
        )
    result = (out.get("result") or "").strip()
    job_status = (out.get("job_status") or "FAILED").strip()
    error = (out.get("error") or "").strip()
    if job_status == "FAILED":
        raise RuntimeError(result or error or "deployer failed")
    if not result:
        raise RuntimeError("Deployer returned empty result")
    return result, job_status
