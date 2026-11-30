"""Trivial Echo graph — Gemini proof-of-life for Phase 3A."""

from __future__ import annotations

import os
from typing import TypedDict

from django.conf import settings
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph

# Declared dependency (plan); REST used for reliability on Windows + timeouts.
import google.generativeai as _genai  # noqa: F401


class EchoState(TypedDict, total=False):
    command: str
    response: str


def _call_gemini(command: str, model_name: str, api_key: str) -> str:
    """Generate content via Gemini REST with shared retry/backoff."""
    from agents.lib.llm import GeminiError, call_gemini

    if api_key:
        os.environ.setdefault("GEMINI_API_KEY", api_key)
    try:
        return call_gemini(command, model=model_name, temperature=0.7, timeout=60.0)
    except GeminiError as exc:
        raise RuntimeError(str(exc)) from exc


def respond(state: EchoState) -> EchoState:
    """Single node: call Gemini with the job command string only."""
    api_key = getattr(settings, "GEMINI_API_KEY", "") or os.environ.get(
        "GEMINI_API_KEY", ""
    )
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")

    model_name = getattr(settings, "GEMINI_MODEL", None) or os.environ.get(
        "GEMINI_MODEL", "gemini-3.5-flash"
    )
    command = (state.get("command") or "").strip()
    if not command:
        raise ValueError("Echo command is empty")

    return {"response": _call_gemini(command, model_name, api_key)}


def build_graph(checkpointer: PostgresSaver):
    builder = StateGraph(EchoState)
    builder.add_node("respond", respond)
    builder.add_edge(START, "respond")
    builder.add_edge("respond", END)
    return builder.compile(checkpointer=checkpointer)


def _checkpoint_conn_string() -> str:
    """
    Session-mode Postgres URL for langgraph-checkpoint-postgres.
    Prefer LANGGRAPH_DATABASE_URL, then DATABASE_URL (session pooler :5432),
    then DIRECT_URL. Skip transaction pooler (:6543) — it breaks checkpoints.
    Railway often cannot reach Supabase direct IPv6 hosts.
    """
    candidates = [
        os.environ.get("LANGGRAPH_DATABASE_URL", "").strip(),
        getattr(settings, "DIRECT_URL", "") or os.environ.get("DIRECT_URL", "").strip(),
        os.environ.get("DATABASE_URL", "").strip(),
    ]
    # Prefer non-6543 URLs; among those, prefer pooler / LANGGRAPH over raw IPv6 direct last.
    ordered = []
    for url in candidates:
        if not url:
            continue
        if ":6543" in url:
            continue
        ordered.append(url)
    # Prefer session pooler (pooler.supabase.com) over db.*.supabase.co when both present
    for url in ordered:
        if "pooler.supabase.com" in url:
            return url
    if ordered:
        return ordered[0]
    raise RuntimeError(
        "Need LANGGRAPH_DATABASE_URL, DATABASE_URL (session :5432), or DIRECT_URL "
        "for langgraph-checkpoint-postgres (not transaction pooler :6543)"
    )


def run_echo(command: str, thread_id: str) -> str:
    """Invoke Echo with Postgres checkpointing (session-mode connection)."""
    conn = _checkpoint_conn_string()

    with PostgresSaver.from_conn_string(conn) as checkpointer:
        checkpointer.setup()
        graph = build_graph(checkpointer)
        out = graph.invoke(
            {"command": command},
            config={"configurable": {"thread_id": thread_id}},
        )
    return (out.get("response") or "").strip()
