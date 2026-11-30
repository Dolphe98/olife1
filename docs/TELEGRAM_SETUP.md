# Telegram worker setup (Phase 5)

Thin transport: Telegram → `AgentJob` → worker agents. Separate Railway service `telegram-worker`.

## Env vars

| Name | Notes |
|------|--------|
| `TELEGRAM_BOT_TOKEN` | BotFather token (secret) |
| `TELEGRAM_ALLOWED_IDS` | Preferred whitelist (comma-separated numeric user IDs) |
| `TELEGRAM_ALLOWED_CHAT_IDS` | Fallback alias if `TELEGRAM_ALLOWED_IDS` unset |

Also needs the same DB/LLM/GitHub vars as the agent worker: `DATABASE_URL`, `DIRECT_URL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GITHUB_TOKEN`, etc.

## Railway — `telegram-worker` (staging) — DONE

Confirmed 2026-11-29 on project **zooming-amazement** / **staging**:

| Item | Value |
|------|--------|
| Service | `telegram-worker` Online |
| Source | `Dolphe98/olife1` @ `staging` |
| Start command | `python manage.py telegram_worker` |
| Tip SHA | `6a1a501` |
| Boot log | `Telegram bot polling, authorized 1 chat IDs` |
| Token log | prefix only (`92428811...`) — never paste full token |

Variables copied from staging `worker` (incl. `TELEGRAM_*`, DB, Gemini, `GITHUB_TOKEN`, `SECRET_KEY`).

### Recreate checklist (if needed)

1. Railway → **zooming-amazement** → **staging** → **+ New** → GitHub Repo → `Dolphe98/olife1`
2. Branch **staging**; name `telegram-worker`
3. Custom start: `python manage.py telegram_worker`
4. Copy variables from **worker**; ensure `TELEGRAM_BOT_TOKEN` + `TELEGRAM_ALLOWED_CHAT_IDS`
5. Deploy → SUCCESS → confirm polling log

## Commands

### Confirmed working (infra + evidence)

| Command | Evidence |
|---------|----------|
| Bot online / polling | Railway deploy logs |
| `/health` | Ran on staging (GA4 row fails on `telegram-worker` — no GA4 creds on that service; other health rows still return) |

### Owner smoke — re-verify job path

DB check after close-out found **0** `AgentJob` rows with `created_by LIKE 'telegram:%'`. Re-run and confirm:

1. `/start` → crew online text  
2. `/health` → 5-row status (expect GA4 fail/empty on telegram-worker until GA4 vars are copied)  
3. `/plan Add a test page` → job UUID  
4. `/status <uuid>` → PENDING / PLANNED / …  
5. `/cancel <uuid>` → CANCELLED  

Deploy/rollback require `/confirm <uuid>` within 5 minutes (else auto-CANCELLED).

## Known limitations

- Audit file `logs/audit/telegram_YYYY-MM-DD.md` is written **inside the Railway container** (ephemeral; not in git). Prefer DB `AgentJob.created_by=telegram:*` as the durable trail, or mount/copy audit if you need files.
- `/health` GA4 check needs `GOOGLE_APPLICATION_CREDENTIALS_JSON` + `GA4_PROPERTY_ID` on `telegram-worker` (present on `web`, not copied by default).
- `/admin/commands/` backup console is stubbed in CRM — Telegram is the live primary transport.
- Do not run two pollers with the same bot token (one `telegram-worker` replica only).

## Security — phone lost / compromise

1. Telegram → **@BotFather** → `/revoke` on this bot (invalidates the token immediately).  
2. Generate a new token; set `TELEGRAM_BOT_TOKEN` on Railway `telegram-worker` (and any other service that holds it).  
3. Redeploy `telegram-worker`.  
4. Optionally tighten `TELEGRAM_ALLOWED_CHAT_IDS` / `TELEGRAM_ALLOWED_IDS`.
