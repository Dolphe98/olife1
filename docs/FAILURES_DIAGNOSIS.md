# Agent job failure diagnosis (Phase 4-2)

Audit window: last 7 days as of 2026-11-29. Source: `agents_agentjob`.

## Status mix (7d)

| Status | Count |
|--------|------:|
| FAILED | 36 |
| SUCCEEDED | 32 |
| PLANNED | 7 |

## Classification (most recent 30 FAILED)

| Category | Count | Notes |
|----------|------:|-------|
| RATE_LIMIT | 11 | HTTP 429 from Gemini during free-tier era |
| GEMINI_FLAKE | 2 | HTTP 503 high demand |
| VALIDATION | 4 | blocked path, LLM refused scope, git push rejected |
| OTHER | 13 | SSL, missing git, not implemented, orchestrator PARTIAL parents, deployer smoke |

**Totals:** `{RATE_LIMIT: 11, GEMINI_FLAKE: 2, VALIDATION: 4, OTHER: 13}`

## Post-upgrade (≥ 2026-11-29 01:00 UTC)

Two FAILED jobs only — both **deployer** Phase 3E-2 smoke:

1. SSL `CERTIFICATE_VERIFY_FAILED` (local/Windows truststore era)
2. `PR not found` (rollback/status smoke against a missing PR)

Owner confirmed these as **historical**, not ongoing Gemini quota failures.

No FAILED jobs after 2026-11-29 02:00 UTC in this audit.

## Verdict

**All material Gemini rate-limit / flake failures are pre-upgrade. Rate limit era. No action.**

Post-upgrade failures are deployer smoke artifacts only.

## Recommendation

Track failed-job rate (24h) as a CRM KPI going forward — consider **Phase 4-3** on the roadmap if operators need a trend tile without opening `/admin/jobs/?status=FAILED`.
