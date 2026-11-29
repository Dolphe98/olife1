# Telegram worker setup (Phase 5)

Thin transport: Telegram → `AgentJob` → worker agents. Separate Railway service.

## Env vars

| Name | Notes |
|------|--------|
| `TELEGRAM_BOT_TOKEN` | BotFather token (secret) |
| `TELEGRAM_ALLOWED_IDS` | Preferred whitelist (comma-separated numeric user IDs) |
| `TELEGRAM_ALLOWED_CHAT_IDS` | Fallback alias if `TELEGRAM_ALLOWED_IDS` unset |

Also needs the same DB/LLM/GitHub vars as the agent worker: `DATABASE_URL`, `DIRECT_URL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GITHUB_TOKEN`, etc.

## Railway UI checklist — create `telegram-worker` (staging)

1. Open Railway → project **zooming-amazement** → environment **staging**.
2. **+ New** → **GitHub Repo** → `Dolphe98/olife1`.
3. Branch: **staging**.
4. Service name: `telegram-worker`.
5. Settings → Deploy → **Custom Start Command**:
   `python manage.py migrate --noinput && python manage.py telegram_worker`
   (or start command only `python manage.py telegram_worker` if migrate runs elsewhere).
6. Variables → copy from existing **worker**:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_ALLOWED_CHAT_IDS` (and/or set `TELEGRAM_ALLOWED_IDS`)
   - `DATABASE_URL`, `DIRECT_URL`
   - `GEMINI_API_KEY`, `GEMINI_MODEL`
   - `GITHUB_TOKEN`
   - Django `SECRET_KEY` / `DJANGO_SECRET_KEY`, `ALLOWED_HOSTS`, feature flags as needed
7. Deploy. Wait for SUCCESS.
8. Logs should show: `Telegram bot polling, authorized N chat IDs` (token only as first 8 chars elsewhere).

## Owner smoke (from your Telegram)

1. `/start` → crew online text  
2. `/health` → 5-row status  
3. `/plan Add a test page` → job UUID  
4. `/status <uuid>` → PENDING/RUNNING/…  
5. `/cancel <uuid>` → cancelled  

Deploy/rollback require `/confirm <uuid>` within 5 minutes.
