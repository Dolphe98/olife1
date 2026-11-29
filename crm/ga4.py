"""GA4 Data API client for CRM (Phase 4-2).

Uses GOOGLE_APPLICATION_CREDENTIALS_JSON + GA4_PROPERTY_ID.
Primary path: google-analytics-data. REST+httpx fallback when local SSL/gRPC fails.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import ssl
import time
from typing import Any

from django.core.cache import cache

logger = logging.getLogger(__name__)

CACHE_TTL = 300  # 5 minutes
CACHE_PREFIX = "crm:ga4:v1"

_SSL_READY = False


def _ensure_ssl() -> None:
    global _SSL_READY
    if _SSL_READY:
        return
    try:
        import certifi

        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
        os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())
        os.environ.setdefault("GRPC_DEFAULT_SSL_ROOTS_FILE_PATH", certifi.where())
    except Exception:  # noqa: BLE001
        pass
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception:  # noqa: BLE001
        pass
    _SSL_READY = True


def _property_id() -> str:
    return (os.environ.get("GA4_PROPERTY_ID") or "").strip()


def _creds_info() -> dict[str, Any] | None:
    raw = (os.environ.get("GOOGLE_APPLICATION_CREDENTIALS_JSON") or "").strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        logger.error("GA4: GOOGLE_APPLICATION_CREDENTIALS_JSON is not valid JSON")
        return None


def _cache_get(key: str):
    return cache.get(f"{CACHE_PREFIX}:{key}")


def _cache_set(key: str, value: Any) -> None:
    cache.set(f"{CACHE_PREFIX}:{key}", value, CACHE_TTL)


def _run_report_grpc(dimensions: list[str], metrics: list[str], days: int, limit: int | None = None):
    _ensure_ssl()
    from google.analytics.data_v1beta import BetaAnalyticsDataClient
    from google.analytics.data_v1beta.types import (
        DateRange,
        Dimension,
        Metric,
        RunReportRequest,
    )

    info = _creds_info()
    prop = _property_id()
    if not info or not prop:
        raise RuntimeError("GA4 credentials or property id missing")

    client = BetaAnalyticsDataClient.from_service_account_info(info)
    req = RunReportRequest(
        property=f"properties/{prop}",
        date_ranges=[DateRange(start_date=f"{days}daysAgo", end_date="today")],
        dimensions=[Dimension(name=d) for d in dimensions],
        metrics=[Metric(name=m) for m in metrics],
        limit=limit or 100000,
    )
    return client.run_report(req)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _access_token_httpx(info: dict[str, Any]) -> str:
    """JWT bearer grant via httpx + truststore (Windows-safe)."""
    import httpx
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    _ensure_ssl()
    now = int(time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    claim = {
        "iss": info["client_email"],
        "scope": "https://www.googleapis.com/auth/analytics.readonly",
        "aud": info.get("token_uri", "https://oauth2.googleapis.com/token"),
        "iat": now,
        "exp": now + 3600,
    }
    h = _b64url(json.dumps(header, separators=(",", ":")).encode())
    c = _b64url(json.dumps(claim, separators=(",", ":")).encode())
    signing_input = f"{h}.{c}".encode()
    key = serialization.load_pem_private_key(
        info["private_key"].encode(), password=None
    )
    sig = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    jwt = f"{h}.{c}.{_b64url(sig)}"

    import truststore

    ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with httpx.Client(verify=ctx, timeout=30.0) as client:
        resp = client.post(
            claim["aud"],
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": jwt,
            },
        )
        resp.raise_for_status()
        return resp.json()["access_token"]


def _run_report_rest(
    dimensions: list[str],
    metrics: list[str],
    days: int,
    limit: int | None = None,
) -> dict[str, Any]:
    import httpx
    import truststore

    _ensure_ssl()
    info = _creds_info()
    prop = _property_id()
    if not info or not prop:
        raise RuntimeError("GA4 credentials or property id missing")
    token = _access_token_httpx(info)
    body = {
        "dateRanges": [{"startDate": f"{days}daysAgo", "endDate": "today"}],
        "dimensions": [{"name": d} for d in dimensions],
        "metrics": [{"name": m} for m in metrics],
        "limit": str(limit or 100000),
    }
    url = f"https://analyticsdata.googleapis.com/v1beta/properties/{prop}:runReport"
    ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with httpx.Client(verify=ctx, timeout=30.0) as client:
        resp = client.post(
            url, headers={"Authorization": f"Bearer {token}"}, json=body
        )
        resp.raise_for_status()
        return resp.json()


def _rows_from_grpc(resp) -> list[dict[str, Any]]:
    rows = []
    for row in resp.rows:
        rows.append(
            {
                "dims": [v.value for v in row.dimension_values],
                "mets": [v.value for v in row.metric_values],
            }
        )
    return rows


def _rows_from_rest(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for row in data.get("rows") or []:
        rows.append(
            {
                "dims": [v.get("value", "") for v in row.get("dimensionValues") or []],
                "mets": [v.get("value", "") for v in row.get("metricValues") or []],
            }
        )
    return rows


def _prefer_rest() -> bool:
    """Windows local SSL often breaks gRPC; Railway Linux prefers the official client."""
    forced = (os.environ.get("CRM_GA4_TRANSPORT") or "").strip().lower()
    if forced == "rest":
        return True
    if forced == "grpc":
        return False
    return os.name == "nt"


def _run_report(
    dimensions: list[str],
    metrics: list[str],
    days: int,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    if _prefer_rest():
        try:
            data = _run_report_rest(dimensions, metrics, days, limit)
            return _rows_from_rest(data)
        except Exception as rest_exc:  # noqa: BLE001
            logger.warning("GA4 REST failed (%s); trying gRPC", rest_exc)
            resp = _run_report_grpc(dimensions, metrics, days, limit)
            return _rows_from_grpc(resp)
    try:
        resp = _run_report_grpc(dimensions, metrics, days, limit)
        return _rows_from_grpc(resp)
    except Exception as grpc_exc:  # noqa: BLE001
        logger.warning("GA4 gRPC failed (%s); trying REST fallback", grpc_exc)
        data = _run_report_rest(dimensions, metrics, days, limit)
        return _rows_from_rest(data)


def health_check() -> bool:
    cached = _cache_get("health")
    if cached is not None:
        return bool(cached)
    ok = False
    try:
        rows = _run_report([], ["sessions"], days=1, limit=1)
        ok = True
        _ = rows  # touch
    except Exception as exc:  # noqa: BLE001
        logger.error("GA4 health_check failed: %s", exc)
        ok = False
    _cache_set("health", ok)
    return ok


def fetch_traffic_last_n_days(days: int = 28) -> list[dict[str, Any]] | None:
    """Return [{date, sessions, users, pageviews}, ...] oldest→newest."""
    cache_key = f"traffic:{days}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    try:
        rows = _run_report(
            dimensions=["date"],
            metrics=["sessions", "totalUsers", "screenPageViews"],
            days=days,
        )
        out = []
        for row in rows:
            raw_date = row["dims"][0]  # YYYYMMDD
            date = f"{raw_date[0:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
            out.append(
                {
                    "date": date,
                    "sessions": int(float(row["mets"][0] or 0)),
                    "users": int(float(row["mets"][1] or 0)),
                    "pageviews": int(float(row["mets"][2] or 0)),
                }
            )
        out.sort(key=lambda r: r["date"])
        _cache_set(cache_key, out)
        return out
    except Exception as exc:  # noqa: BLE001
        logger.error("GA4 fetch_traffic_last_n_days failed: %s", exc)
        return None


def fetch_top_pages(days: int = 28, limit: int = 10) -> list[dict[str, Any]] | None:
    cache_key = f"pages:{days}:{limit}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    try:
        rows = _run_report(
            dimensions=["pagePath"],
            metrics=["screenPageViews", "totalUsers"],
            days=days,
            limit=limit,
        )
        out = [
            {
                "path": row["dims"][0],
                "pageviews": int(float(row["mets"][0] or 0)),
                "unique_users": int(float(row["mets"][1] or 0)),
            }
            for row in rows
        ]
        out.sort(key=lambda r: r["pageviews"], reverse=True)
        out = out[:limit]
        _cache_set(cache_key, out)
        return out
    except Exception as exc:  # noqa: BLE001
        logger.error("GA4 fetch_top_pages failed: %s", exc)
        return None


def fetch_traffic_sources(
    days: int = 28, limit: int = 5
) -> list[dict[str, Any]] | None:
    cache_key = f"sources:{days}:{limit}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    try:
        rows = _run_report(
            dimensions=["sessionSource"],
            metrics=["sessions"],
            days=days,
            limit=limit,
        )
        parsed = [
            {
                "source": row["dims"][0] or "(direct)",
                "sessions": int(float(row["mets"][0] or 0)),
            }
            for row in rows
        ]
        parsed.sort(key=lambda r: r["sessions"], reverse=True)
        parsed = parsed[:limit]
        total = sum(r["sessions"] for r in parsed) or 1
        for row in parsed:
            row["pct"] = round((row["sessions"] / total) * 100, 1)
        _cache_set(cache_key, parsed)
        return parsed
    except Exception as exc:  # noqa: BLE001
        logger.error("GA4 fetch_traffic_sources failed: %s", exc)
        return None


def traffic_totals(series: list[dict[str, Any]] | None) -> dict[str, int] | None:
    if series is None:
        return None
    return {
        "sessions": sum(r["sessions"] for r in series),
        "users": sum(r["users"] for r in series),
        "pageviews": sum(r["pageviews"] for r in series),
    }


def sparkline_svg(series: list[dict[str, Any]] | None, width: int = 320, height: int = 56) -> str:
    """Simple polyline sparkline from sessions; empty path if no data."""
    if not series:
        # Flat baseline so SVG still renders when GA4 returns empty/null.
        return (
            f'<svg class="crm-sparkline" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}" aria-hidden="true">'
            f'<polyline fill="none" stroke="currentColor" stroke-width="2" '
            f'points="0,{height // 2} {width},{height // 2}"/></svg>'
        )
    values = [max(0, int(r.get("sessions") or 0)) for r in series]
    vmax = max(values) or 1
    n = len(values)
    if n == 1:
        points = f"0,{height // 2} {width},{height // 2}"
    else:
        pts = []
        for i, v in enumerate(values):
            x = (i / (n - 1)) * (width - 2) + 1
            y = height - 2 - ((v / vmax) * (height - 4))
            pts.append(f"{x:.1f},{y:.1f}")
        points = " ".join(pts)
    return (
        f'<svg class="crm-sparkline" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" '
        f'aria-label="Sessions sparkline last {n} days">'
        f'<polyline fill="none" stroke="currentColor" stroke-width="2" '
        f'points="{points}"/></svg>'
    )
