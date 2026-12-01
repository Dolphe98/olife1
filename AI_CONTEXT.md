# AI_CONTEXT — Olife1

For AI agents and Cursor sessions. Read this before writing any code.

## What this repo is

Django 5.2 + templates site for olife1.com, plus a self-hosted LangGraph agent crew (System A) that plans work, opens GitHub PRs, and can merge to `staging` via Deployer. Telegram and staff CRM are the control plane. Production promote is always a human merge to `main`. System B (content pipeline) is not in this repo yet.

## Stack (locked, do not change without owner approval)

- Python 3.12, Django 5.2, Django templates (no React/Next)
- Supabase Postgres (shared staging + prod)
- LangGraph library for agent orchestration (not LangGraph Platform)
- Railway hosting (`staging` auto-deploy from `staging` branch; prod auto-deploy from `main`)
- python-telegram-bot for remote control
- Google Gemini via REST in `agents/lib/llm.py` (not SDK — SDK hung on SSL in testing)

## Where things live

| Concern | Path |
|---------|------|
| Agents | `agents/` |
| Agent graphs | `agents/graphs/` |
| Agent models | `agents/models.py` |
| Telegram | `agents/telegram/` |
| Worker commands | `agents/management/commands/` |
| Site models | `sitepages/models.py` |
| Site views | `sitepages/views.py` |
| Site urls | `sitepages/urls.py`, `config/urls.py` |
| Templates | `templates/` |
| CSS | `static/css/site.css` |
| CRM | `crm/` |
| GA4 client | `crm/ga4.py` |
| Docs | `docs/` |
| Human overview | `README.md` |
| This file | `AI_CONTEXT.md` |

### Live graphs (System A)

`echo`, `site_auditor`, `architect`, `backend_builder`, `frontend_builder`, `orchestrator`, `deployer`

## Blocklist (agents)

Enforced in `agents/graphs/backend_builder.py::BLOCKED_PATH_PATTERNS`.

Includes (non-exhaustive): `**/migrations/**`, `config/settings.py`, `config/urls.py`, `.env*`, `Dockerfile`, `requirements.txt`, `.github/workflows/**`, railway/docker compose files.

Do not weaken. Do not add files agents "need" outside PRs.

## Whitelist (agents)

Enforced in `agents/graphs/frontend_builder.py::ALLOWED_PATH_PATTERNS`.

- `templates/**`
- `static/css/**`
- `static/js/**`
- `static/img/**`

Only. Caps: backend 500 lines / 10 files; frontend 300 lines / 5 files.

## Async rules (hard-won lesson)

- python-telegram-bot v21 is async
- Django ORM is sync
- Handlers call ORM via `sync_to_async(..., thread_sensitive=True)`
- All wrapping happens at `bot.py` dispatch call site, **not** in handlers
- Tests in `agents/telegram/tests/test_async_safe.py` guard this
- Do **not** set `DJANGO_ALLOW_ASYNC_UNSAFE` — `telegram_worker` refuses to boot

## Migration policy

- Agents **NEVER** create migrations (blocklisted)
- When a model changes: human runs `makemigrations` + `migrate`
- Migrations must be reversible
- Test on staging before `main` merge

## Deploy policy

- Staging: agents can merge PRs via Deployer (`/deploy`)
- Prod: manual merge only (owner)
- Rollback staging: `/rollback <PR>` (Deployer)
- Rollback prod: `git revert <merge_sha>` + push `main` (human)
- Auto-deploy fires quickly on branch push to Railway
- Do **not** `railway up` — bypasses GitHub autodeploy; `/ping/` lacks `RAILWAY_GIT_COMMIT_SHA`

Deployer gates: PR open, `base=staging`, `head=agent/*`, label `agent-generated`, no forbidden paths. Never merges to `main`. Never touches production Railway.

## Retry policy (LLM)

- `agents/lib/llm.py::call_gemini`
- 3 retries, backoff 2/4/8s + jitter
- Retries on 429 / 5xx / timeout / empty
- Do **not** add `DJANGO_ALLOW_ASYNC_UNSAFE`

## Testing

- `python manage.py test agents.telegram`
- `python manage.py test agents` (broader)
- `agents/lib/llm.py` has unit tests
- `make check` / `python manage.py check` required before merge

## Feature flags

- `FEATURE_AGENTS`: cosmetic only (no runtime gate — worker presence is the real control)
- `FEATURE_COMMENTS`, `FEATURE_GA4`, `FEATURE_GOOGLE_LOGIN`, `FEATURE_NEWSLETTER`, `FEATURE_STORE`: read by templates/settings
- Setting a flag is **not** the same as enabling a feature — verify templates respect the flag

## Common pitfalls

1. Do not pin `Django==X` in requirements without checking protobuf compat (`google-analytics-data` pins older protobuf)
2. Do not run `makemigrations --fake` (breaks migration integrity)
3. Do not `railway up` (see deploy policy)
4. Do not merge to `main` for code changes without staging verification
5. Do not create new agents without tests
6. Do not bypass BackendBuilder blocklist or FrontendBuilder whitelist
7. Async ORM without `sync_to_async(..., thread_sensitive=True)` → `SynchronousOnlyOperation`

## What's next (System B scope)

When starting System B work, expand this section:

- Content pipeline agents (trend hunt, writer, social repurpose, media gen)
- Distinct from System A's website maintenance crew
- Will publish to olife1.com's DB
- Will use ElevenLabs, image gen, video gen

## Update rules for this file

- Add an agent → update "Where things live" / live graphs list and README agent table
- Change deploy policy → update "Deploy policy"
- Fix a hard-won bug → add to "Common pitfalls"
- Keep under 400 lines. Precision over prose.
