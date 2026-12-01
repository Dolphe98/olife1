# Olife1 — Self-Maintaining Blog

Olife1 is the Django rebuild of [olife1.com](https://olife1.com): a dark-themed blog with Fragments, CRM, and a self-hosted LangGraph agent crew. Staging/prod run on Railway against shared Supabase Postgres. Telegram + `/admin/commands/` drive the agents. System A (site maintenance) is live; System B (content machine) is not started. Agents open PRs and can merge to `staging` only — production stays a manual merge to `main`.

## Live URLs

- Production: https://olife1.com (`main` branch)
- Staging: https://web-staging-12855354.up.railway.app (`staging` branch)
- CRM: https://olife1.com/admin/ (staff login required)
- Telegram bot: `@<bot_handle>` (owner whitelist enforced via `TELEGRAM_ALLOWED_CHAT_IDS` / `TELEGRAM_ALLOWED_IDS`)

## Architecture

```text
Telegram ──► telegram-worker ──► AgentJob rows
                                      │
                                      ▼
                              agent_worker (LangGraph)
                                      │
                    ┌─────────────────┼─────────────────┐
                    ▼                 ▼                 ▼
              read agents      write agents         deployer
           (auditor/arch/echo) (BE/FE builders)   (merge staging)
                    │                 │                 │
                    └────────┬────────┘                 │
                             ▼                          ▼
                      GitHub PR (agent/*) ──► merge → staging
                                                      │
                                                      ▼
                                           Railway auto-deploy
                                           (web + worker + telegram)

Prod: owner merges PR/branch → main on GitHub
    → Railway production web auto-deploy → https://olife1.com
    (agents NEVER merge to main)
```

## The 7 Agents

| agent_name | type | purpose | what it can touch |
|------------|------|---------|-------------------|
| `echo` | read / meta | Gemini proof-of-life | LLM only; no repo writes |
| `site_auditor` | read | Live URL / SSL / health inventory | HTTP + DNS; no git writes |
| `architect` | read | Code-vs-spec drift report | Reads docs + repo; no writes |
| `backend_builder` | write | Models/views/backend PRs | Repo via PR; **blocklist** enforced |
| `frontend_builder` | write | Templates/CSS/JS PRs | **Whitelist** only: templates/, static/css\|js\|img/ |
| `orchestrator` | meta | `/plan` + `/approve` DAG | Creates child jobs; never merges |
| `deployer` | write (git) | Merge/rollback agent PRs on staging | GitHub merge to `staging` only; health-check |

## Day-to-Day Usage

### Telegram (`agents/telegram/handlers.py`)

| Command | Usage |
|---------|--------|
| `/start` | Greeting |
| `/help` | Command list |
| `/plan <task>` | Create PLANNED orchestrator job |
| `/approve <job_uuid>` | Dispatch sub-agents / open PRs |
| `/deploy <PR_number>` | Merge agent PR → staging + health-check |
| `/rollback <PR_number>` | Revert merge on staging + verify |
| `/status <job_uuid>` | Job status |
| `/jobs` | Recent jobs |
| `/health` | Staging/prod health snapshot |
| `/confirm <job_uuid>` | Confirm gated action |
| `/cancel <job_uuid>` | Cancel PENDING / PLANNED (not RUNNING) |

### CRM (`/admin/`, staff)

| Path | Purpose |
|------|---------|
| `/admin/` | Dashboard KPIs |
| `/admin/jobs/` | AgentJob list |
| `/admin/jobs/<uuid>/` | Job detail |
| `/admin/deploys/` | DeployEvent list |
| `/admin/deploys/rollback/<pr>/` | Rollback action |
| `/admin/commands/` | Web console (same command strings) |

Django admin remains at `/django-admin/`.

## Development Workflow

1. `/plan <task>` — creates PLANNED `AgentJob` (orchestrator)
2. `/approve <uuid>` — dispatches sub-agents, opens GitHub PRs
3. Review PR on GitHub (`base=staging`, `head=agent/*`, label `agent-generated`)
4. `/deploy <PR_number>` — merge to staging, Railway auto-deploy, health-check
5. If broken: `/rollback <PR_number>` — revert + verify
6. Promote to prod: **human** merges to `main` after staging looks good

## Safety Boundaries (READ FIRST)

- Agents **NEVER** merge to `main` (production = manual)
- Agents **NEVER** touch migrations (schema = human-only)
- Agents **NEVER** touch `config/settings.py`, `config/urls.py`, `requirements.txt`, `.env*`, `Dockerfile`, `.github/`
- BackendBuilder blocklist enforced in code (`BLOCKED_PATH_PATTERNS`) — not prompt-only
- FrontendBuilder whitelist: `templates/`, `static/css/`, `static/js/`, `static/img/` ONLY
- Max **500 lines / 10 files** per backend job; **300 lines / 5 files** per frontend job
- Deployer requires: PR open, `base=staging`, `head=agent/*`, label `agent-generated`, no forbidden paths
- Do not run `railway up` (bypasses GitHub autodeploy / breaks `/ping/` SHA)
- Do not set `DJANGO_ALLOW_ASYNC_UNSAFE` (`telegram_worker` refuses to boot)

## File Structure

```text
olife1/
├── agents/                 # LangGraph crew + Telegram
│   ├── graphs/             # echo, site_auditor, architect, builders, orchestrator, deployer
│   ├── lib/llm.py          # Gemini REST + retries
│   ├── management/commands/# agent_worker, telegram_worker
│   ├── models.py           # AgentJob, TelegramEvent
│   └── telegram/           # bot, handlers, tests
├── sitepages/              # Public site models/views/urls
├── crm/                    # Staff /admin CRM + GA4
├── config/                 # settings.py, urls.py, wsgi
├── templates/              # Django templates
├── static/css|js|img/      # Frontend assets
├── docs/                   # Brand, setup, handoff
├── AI_CONTEXT.md           # Machine-readable context (read first)
├── README.md               # This file
├── requirements.txt
└── manage.py
```

## Environment Variables (names only)

Never put values here.

**Django core:** `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `ALLOW_SQLITE`, `SECURE_SSL_REDIRECT`

**Database:** `DATABASE_URL`, `DIRECT_URL`

**Supabase:** `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`, `SUPABASE_STORAGE_BUCKET`, `SUPABASE_PRIVATE_EXPORTS_BUCKET`

**LLM:** `GEMINI_API_KEY`, `GEMINI_MODEL`

**GitHub:** `GITHUB_TOKEN`

**GA4:** `GA4_PROPERTY_ID`, `GA4_MEASUREMENT_ID`, `FEATURE_GA4`, `GOOGLE_APPLICATION_CREDENTIALS_JSON`

**Telegram:** `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_CHAT_IDS` (also `TELEGRAM_ALLOWED_IDS`)

**Feature flags:** `FEATURE_AGENTS`, `FEATURE_COMMENTS`, `FEATURE_GOOGLE_LOGIN`, `FEATURE_NEWSLETTER`, `FEATURE_STORE`, `STORE_URL`

## What's Built vs Not Built

| System | Status | Notes |
|--------|--------|-------|
| System A (site + crew) | ✅ Complete | 7 agents live, CRM, Telegram |
| System B (content machine) | ⬜ Not started | Will write/repurpose/publish |
| Deployer to prod | ⬜ Manual by design | Owner merges `main` |
| Content creation | ⬜ System B scope | — |
| Social repurposing | ⬜ System B scope | — |
| Media generation | ⬜ System B scope | — |

## Adding a New Agent

1. Create `agents/graphs/<name>.py`
2. Export / document in `agents/graphs/__init__.py`
3. Dispatch branch in `agent_worker.py`
4. Unit tests under `agents/telegram/tests/` (and agent-specific tests)
5. Telegram handler in `handlers.py` if command-facing
6. Document in this README's agent table **and** `AI_CONTEXT.md`

## Costs (monthly estimate)

Railway ~$5–10, Gemini ~$0.50–3, everything else $0 → **~$6–15/mo**

## Troubleshooting

- Telegram replies `Error:` → Railway `telegram-worker` / `worker` logs; run `/health`
- PR stuck open → `/status <uuid>`; check `agent_worker` logs
- Deploy red on staging → `/rollback <PR>`
- Site 500 → production `web` logs; consider human rollback on `main`
- `/ping/` SHA missing → you probably used `railway up`; redeploy via git push

## Machine context

For Cursor / agents: read **[AI_CONTEXT.md](./AI_CONTEXT.md)** before writing code. Handoff index: [docs/AI_HANDOFF.md](./docs/AI_HANDOFF.md).
