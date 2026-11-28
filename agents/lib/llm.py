"""Gemini REST client with exponential backoff (no SDK)."""

from __future__ import annotations

import logging
import os
import random
import time
from typing import Optional

import certifi
import httpx

logger = logging.getLogger(__name__)

_RETRYABLE_HTTP = frozenset({429, 500, 502, 503, 504})


class GeminiError(Exception):
    """Raised after retries are exhausted, or on non-retryable failures."""


def _ensure_ssl_certs() -> None:
    """Prefer OS trust store (Windows); fall back to certifi."""
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception:
        ca = certifi.where()
        os.environ.setdefault("SSL_CERT_FILE", ca)
        os.environ.setdefault("REQUESTS_CA_BUNDLE", ca)
        os.environ.setdefault("GRPC_DEFAULT_SSL_ROOTS_FILE_PATH", ca)


def call_gemini(
    prompt: str,
    *,
    model: Optional[str] = None,
    max_retries: int = 3,
    temperature: float = 0.7,
    expect_json: bool = False,
    timeout: float = 30.0,
) -> str:
    """
    Call Gemini REST API with exponential backoff.
    Retries on: 429, 500, 502, 503, 504, timeouts, empty responses.
    Backoff: 2s, 4s, 8s between retries (jittered).
    Raises GeminiError after all retries exhausted (caller marks job FAILED
    with reason stored — no dead-letter table in v1).
    """
    _ensure_ssl_certs()
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        # Django settings may load the key before os.environ is mirrored.
        try:
            from django.conf import settings

            api_key = getattr(settings, "GEMINI_API_KEY", "") or ""
        except Exception:
            api_key = ""
    if not api_key:
        raise GeminiError("GEMINI_API_KEY not set")

    model = model or os.environ.get("GEMINI_MODEL")
    if not model:
        try:
            from django.conf import settings

            model = getattr(settings, "GEMINI_MODEL", None)
        except Exception:
            model = None
    model = model or "gemini-2.0-flash"

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    gen_cfg: dict = {"temperature": temperature}
    if expect_json:
        gen_cfg["responseMimeType"] = "application/json"

    backoff = [2, 4, 8]
    last_err: str | None = None

    for attempt in range(max_retries):
        try:
            with httpx.Client(timeout=timeout) as c:
                r = c.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": gen_cfg,
                    },
                )
            if r.status_code in _RETRYABLE_HTTP:
                last_err = f"HTTP {r.status_code}"
                raise GeminiError(last_err)
            r.raise_for_status()
            data = r.json()
            try:
                text = data["candidates"][0]["content"]["parts"][0]["text"]
            except (KeyError, IndexError, TypeError) as exc:
                last_err = f"malformed response: {exc}"
                raise GeminiError(last_err) from exc
            if not text or not text.strip():
                last_err = "empty response"
                raise GeminiError(last_err)
            return text
        except (httpx.TimeoutException, GeminiError) as e:
            last_err = str(e)
            if attempt < max_retries - 1:
                delay = backoff[min(attempt, len(backoff) - 1)] + random.uniform(0, 0.5)
                logger.warning(
                    "Gemini retry %s/%s after %s; sleep %.1fs",
                    attempt + 1,
                    max_retries,
                    last_err,
                    delay,
                )
                time.sleep(delay)
                continue
            raise GeminiError(f"All {max_retries} retries failed: {last_err}") from e
        except Exception as e:
            raise GeminiError(f"Non-retryable: {e}") from e

    raise GeminiError(f"All {max_retries} retries failed: {last_err}")
