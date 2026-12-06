"""Cloudflare Turnstile server-side token verification."""

from __future__ import annotations

import logging

import httpx
from django.conf import settings

logger = logging.getLogger(__name__)

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def turnstile_configured() -> bool:
    return bool(
        (settings.TURNSTILE_SITE_KEY or "").strip()
        and (settings.TURNSTILE_SECRET_KEY or "").strip()
    )


def verify_turnstile(token: str, remote_ip: str | None = None) -> bool:
    """
    Validate a Turnstile response token with Cloudflare Siteverify.

    Returns True only when configured and Cloudflare reports success.
    When keys are missing (local/dev without Turnstile), returns True so
    forms stay usable — staging/prod must set keys.
    """
    if not turnstile_configured():
        return True

    token = (token or "").strip()
    if not token:
        return False

    payload: dict[str, str] = {
        "secret": settings.TURNSTILE_SECRET_KEY.strip(),
        "response": token,
    }
    if remote_ip:
        payload["remoteip"] = remote_ip

    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(SITEVERIFY_URL, data=payload)
            resp.raise_for_status()
            data = resp.json()
    except Exception:
        logger.exception("Turnstile siteverify request failed")
        return False

    ok = bool(data.get("success"))
    if not ok:
        logger.warning(
            "Turnstile verification failed: %s",
            data.get("error-codes") or data,
        )
    return ok
