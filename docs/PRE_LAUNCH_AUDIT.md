# Phase 6A — Pre-Launch Audit (READ-ONLY)

**Date:** 2026-11-30  
**Auditor:** Cursor agent (diagnosis only — no fixes applied)  
**Scope:** Staging only for mutation risk; prod = GET / env-name inventory only  
**Supabase project (shared staging+prod assumption):** `zmyaljxmwexfnipidqwx`  
**Railway project:** `zooming-amazement` (`3d5b2d91-3471-4808-9fa0-a06074029af2`)

---

## Executive summary

- **Can we launch today?** **NO / NEEDS FIXES**
- **Blockers:** **3**
- **High-priority:** **5**
- **Total estimated effort to launch-ready:** **~4–6 hours** (excluding optional SEO polish beyond sitemap/robots)

**Immediate blocker (reported mid-audit):** Production `web` has **no** `DATABASE_URL` / Supabase / feature / GA4 / Telegram vars (only Django core + Railway injects). Promoting staging → prod **will fail or fall back unsafely**. Do not merge to `main` until prod env is mirrored (minus staging-only knobs).

**Shared-DB assumption (owner-locked):** Staging and prod share Supabase `zmyaljxmwexfnipidqwx`. **Flagged as unsafe for v1 as currently configured** — not because sharing is impossible, but because **RLS is OFF on all `sitepages_*` tables while `anon`/`authenticated` retain full table privileges**, and PostgREST returns data for `sitepages_post`, `sitepages_subscriber`, and `sitepages_contactmessage` with the anon key. One public API key + shared DB = prod content + PII writable/readable via REST. Owner must accept residual risk or fix before promote.

---

## 0. State snapshot

### 0a — Staging services (Railway)

| Service | Env | Status | Branch (config) | Last deploy (UTC) | Deploy id | Notes |
|---------|-----|--------|-----------------|-------------------|-----------|-------|
| **web** | staging | SUCCESS | `staging` | 2026-11-29T19:41:13Z | `7f169530-…` | Domains: `web-staging-12855354…`, `web-staging-bae4f471…` |
| **worker** | staging | SUCCESS | `staging` | 2026-11-29T19:41:33Z | `bc047ebd-…` | |
| **telegram-worker** | staging | SUCCESS | repo only (no branch in config) | 2026-11-30T15:21:27Z | `a1dcfc4c-…` | Redeployed after cancel-widen merge |

**Git tip:** `origin/staging` = `a92dd65` (Merge PR #31 phase-5-cancel-widen, 2026-11-30).  
Prior deploy metadata showed commit `6a1a501` (PR #29). Commits after that (`69e63ef`…`a92dd65`) landed after the last **web/worker** deploy timestamp → **staging web/worker likely behind tip**; telegram-worker timing matches tip.

**`/ping/` on staging:** `{"pong":"dev",…}` — does **not** expose deploy SHA (unhelpful for SHA verification).

### 0a — Production (read-only)

| Service | Env | Status | Branch | Commit | Last deploy (UTC) |
|---------|-----|--------|--------|--------|-------------------|
| **web** | production | SUCCESS | `main` (source has no branch pin in describe; deploy metadata) | **`e5999fe`** | 2026-11-28T21:30:57Z |

- Confirmed: prod still on **`main` @ `e5999fe`** (matches expected).
- Prod services: **web only** (no worker / telegram-worker in production env).
- Prod `/ping/` → **404** (untouched).
- Prod `/` → **200** (old site still up).

**Prod env var names only (CRITICAL):**  
`ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DEBUG`, `SECRET_KEY`, `SECURE_SSL_REDIRECT` (+ Railway injects).  
**Missing vs staging:** `DATABASE_URL`, `DIRECT_URL`, all `SUPABASE_*`, `FEATURE_*`, `GA4_*`, `GEMINI_*`, `GITHUB_TOKEN`, Telegram keys, `SEED_ON_BOOT`, etc.

### 0b — Staging content inventory (Supabase)

| Table | Count |
|-------|------:|
| post | 3 |
| fragment | 4 |
| page | 0 |
| category | 0 |
| tag | 0 |
| media | 0 |
| comment | 0 |
| subscriber | 0 |
| `storage.objects` bucket `media` | 0 |

**Posts:** The Separation of the Only One; The Infinite Waters; What If the Sky is a Vault?  
**Fragments:** Don't Ever Forget; Light and Dark Duality; No Witness Dark Side; The Dust of Existence  

Note: staging start command includes `seed_content` and `SEED_ON_BOOT=true` — shared DB will be re-seeded on every web boot.

### 0c — Staging routes (`https://web-staging-12855354.up.railway.app`)

| Route | Status | Expected |
|-------|--------|----------|
| `/` | 200 | OK |
| `/blog/` | 200 | OK |
| `/fragments/` | 200 | OK |
| `/about/` | 200 | OK |
| `/contact/` | 200 | OK |
| `/privacy/` | 200 | OK |
| `/copyright/` | 200 | OK |
| `/admin/` | 302 | OK (auth) |
| `/django-admin/` | 302 | OK (auth) |
| `/healthz` | 200 | OK |
| `/ping/` | 200 | OK |
| `/sitemap.xml` | **404** | Expected FAIL |
| `/robots.txt` | **404** | Expected FAIL |
| `/newsletter/` | **404** | Expected FAIL |
| `/podcast/` | **404** | Expected FAIL |
| `/store/` | **404** | Expected FAIL |

---

## 1. Security

### 1a — RLS state

**All** `sitepages_*` tables have **`rowsecurity = false`**:

`category`, `comment`, `contactmessage`, `contentpipelineitem`, `deployevent`, `fragment`, `media`, `page`, `post`, `post_categories`, `post_tags`, `profile`, `subscriber`, `tag`.

Matches expected Phase 2.5 regression (tables recreated without RLS).

### 1a+ — PostgREST exposure (escalation)

With staging `SUPABASE_ANON_KEY` (not printed): HTTP probes against Supabase REST:

| Resource | HTTP |
|----------|------|
| `sitepages_post` | **206** (readable) |
| `sitepages_subscriber` | **200** |
| `sitepages_contactmessage` | **200** |

`anon` / `authenticated` grants include **SELECT, INSERT, UPDATE, DELETE, TRUNCATE** on these tables.  
**Severity:** treat as **BLOCKER** for shared staging+prod DB until RLS is ON with correct policies **or** Data API privileges for `anon`/`authenticated` are revoked on sensitive tables (Django-only access via `DATABASE_URL`).

### 1b — Legacy empty tables

| Table | Rows |
|-------|-----:|
| crm_deployevent | 0 |
| crm_contentpipelineitem | 0 |
| sitepages_deployevent | 0 |
| sitepages_contentpipelineitem | 0 |

All empty → safe to plan drop later (owner confirm). Do **not** drop in 6A.

### 1c — Secret exposure scan (git)

| Needle | Result |
|--------|--------|
| `postgres://` | Hits in `.env.example` placeholders only (e.g. commit `240c703`) — **not real secrets** |
| `sk-` | False positive (binary/SVG path content in `e5999fe`) — **no API keys** |
| `xoxb-` | No hits |
| `ghp_` | No hits |
| `AIza` | No hits |

**Verdict:** No commit SHAs identified as containing real secret values in this scan.

### 1d — Public env exposure (anon)

| Route | Staging | Prod |
|-------|---------|------|
| `/admin/jobs/` | **302** | **302** |
| `/django-admin/` | **302** | **404** (old code; no django-admin path) |
| `/admin/` | **302** | **302** |

No anon **200** on staff surfaces → **not** an HTTP admin hole. (DB REST hole above is separate.)

---

## 2. SEO

### 2a — Meta tags in `templates/base.html`

| Item | Present? |
|------|----------|
| `<title>` block | YES |
| `<meta name="description">` | YES (block `meta_description`) |
| OpenGraph (`og:title`, `og:description`, `og:image`) | **NO** |
| Twitter card tags | **NO** |
| `<link rel="canonical">` | **NO** |
| GA4 gtag (conditional) | YES in template, gated by flags |

### 2b — Sitemap and robots

- Live: `/sitemap.xml` **404**, `/robots.txt` **404**
- Code: no Django sitemap/robots views found under `sitepages/` / `config/` / `templates/` (only planned in `ARCHITECTURE.md` / Architect checklist)
- **Missing for launch SEO**

### 2c — Per-post meta (`templates/sitepages/blog_post.html`)

- Sets `title` and `meta_description` (+ optional keywords)
- Does **not** emit `og:title`, `og:image`, `canonical`, Twitter tags from Post model

---

## 3. GA4

### 3a — Script presence

Installed in `templates/base.html` behind `{% if FEATURE_GA4 and GA4_MEASUREMENT_ID %}`.

### 3b — Measurement ID (staging web)

| Var | Value |
|-----|-------|
| `GA4_MEASUREMENT_ID` | `G-8V45LZ3FXR` (public) |
| `FEATURE_GA4` | **`false`** |
| Live HTML gtag | **Absent** (flag off) |

This explains Phase 4-2 **0 sessions** on staging: tracking code never ships while `FEATURE_GA4=false`.

### 3c — Realtime test

**Not run as a pass.** With `FEATURE_GA4=false`, a browser visit cannot register hits via site gtag. Owner visit during audit would still show **0** until flag is enabled and redeployed. Re-test after 6A-2 enables `FEATURE_GA4=true` on staging (and prod when ready).

---

## 4. Cleanup inventory

| Residue | Present? | Notes |
|---------|----------|-------|
| `<meta name=agent-builder content=frontend-builder-v1>` | **YES** (live staging HTML) | Remove before launch |
| `/pong/` in `sitepages/urls.py` | **NO** (404 live) | Already gone |
| `/uptime/` | **NO** (404 live) | Already gone |
| smoke-test / test- URL prefixes | **NO** in `sitepages/urls.py` | Clean |
| Open smoke-test PRs on GitHub | **0** open PRs | Clean |

`/ping/` remains (intentional health helper) — decide keep vs remove for prod.

---

## 5. Agents + models

### 5a — Registered agents (implemented)

From `agents/graphs/` + `agent_worker.py`:

| Live agent | Status |
|------------|--------|
| echo | live |
| site_auditor | live |
| architect | live |
| backend_builder | live |
| frontend_builder | live |
| orchestrator | live |
| deployer | live |

### 5b — Drift vs `AGENTS.md` topology

| Spec agent | Implemented? |
|------------|---------------|
| Orchestrator | YES |
| Architect | YES |
| Designer | **NO** |
| FrontendBuilder | YES |
| BackendBuilder | YES |
| ContentMigrator | **NO** |
| SEOSpecialist | **NO** |
| CRMBuilder | **NO** (CRM is Django app/views, not a LangGraph agent) |
| Deployer | YES |
| QAInspector | **NO** |
| BrandVoice | **NO** |
| SiteAuditor | YES |

**Drift:** 7/12 topology agents live. Acceptable for v1 if owner accepts CRM as app-not-agent and defers Designer/SEO/QA/BrandVoice/ContentMigrator.

### 5c — Models vs `DATA_MODEL.md`

`sitepages` models present: Media, Category, Tag, Post, Fragment, Page, Profile, Comment, ContactMessage, Subscriber, ContentPipelineItem, DeployEvent.  
Agents: AgentJob, TelegramEvent.

**Parity:** Core DATA_MODEL entities present. CRM helpers exist both under `sitepages_*` and empty `crm_*` tables (duplication / legacy). No missing Comment/Profile classes in code.

---

## 6. Content parity (staging vs prod)

Public-facing titles/structure:

| Surface | Staging | Prod (`olife1.com`) | Verdict |
|---------|---------|---------------------|---------|
| Home title / H1 | Sanctuary… / brave enough… | Same | **PARITY** |
| Blog posts | Sky Vault / Infinite Waters / Separation | Same three cards | **PARITY** |
| Fragments | 4 images/titles | Same four | **PARITY** |
| About | The Vision + quote | Same | **PARITY** |

**Code drift:** prod = old `e5999fe` Django rebuild; staging = Phase 5 stack. **Content presentation PARITY** (seeded/static), **runtime/feature DRIFT** (agents, CRM, Telegram, flags exist only on staging).

Because DB is shared and both sides seed/serve the same catalog, promote will not “import” new editorial content — it will switch **code** onto the same data (once prod has DB env).

---

## 7. Prioritized fix list (for 6A-2)

| Priority | Fix | Risk if not done | Effort |
|----------|-----|------------------|--------|
| **BLOCKER** | Mirror required Railway env onto **production** `web` (and decide worker/telegram for prod): at minimum `DATABASE_URL`/`DIRECT_URL`, `SUPABASE_*`, secrets, feature flags. **Do not copy** staging-only debug. Confirm `DEBUG=False`, `SEED_ON_BOOT` policy. | Prod crash / wrong DB / silent SQLite on promote | 30–45 min |
| **BLOCKER** | Re-enable **RLS** (or revoke `anon`/`authenticated` privileges) on all `sitepages_*` (+ CRM/agent tables as needed); verify PostgREST returns 401/empty for anon on private tables | Public read/write of posts, subscribers, contact messages via REST; shared DB = prod blast radius | 1–2 h |
| **BLOCKER** | Decide + document **shared Supabase** residual risk after RLS fix; if owner rejects sharing, provision separate prod project (out of band) | Accidental staging seed/migrate/wipe hits prod data (`SEED_ON_BOOT=true` today) | 15 min decision; hours if split |
| **HIGH** | Set staging `FEATURE_GA4=true`, redeploy, verify realtime; then plan prod | Analytics stays at 0; blind launch | 15–30 min |
| **HIGH** | Add `/robots.txt` + `/sitemap.xml` (and ideally RSS later) | SEO crawl gaps | 1 h |
| **HIGH** | Add OG/Twitter/canonical (base + post detail) | Weak social previews | 1 h |
| **HIGH** | Redeploy staging **web/worker** to `origin/staging` tip `a92dd65` so Telegram fixes and site code match | Drift between bot and site | 15 min |
| **MEDIUM** | Remove `agent-builder` meta residue | Minor fingerprint / unprofessional | 5 min |
| **MEDIUM** | Confirm prod needs `worker` + `telegram-worker` before promote | Agents/Telegram dead in prod | 20 min + deploy |
| **MEDIUM** | Fix `/ping/` to return real short SHA (or remove for prod) | Harder incident debug | 15 min |
| **LOW** | Drop empty duplicate `crm_*` / unused pipeline tables after owner OK | Clutter only | 15 min |
| **LOW** | Stub `/newsletter/`, `/podcast/`, `/store/` if nav promises them | Soft 404 UX | 30–60 min |

**Order:** BLOCKER → HIGH → MEDIUM → LOW.  
**Estimated total to launch-ready:** **~4–6 hours**.

---

## Prod safety

| Check | Result |
|-------|--------|
| Prod `/ping/` 404 (untouched) | **YES** |
| Prod `/` still old code | **YES** (`e5999fe` content/code era) |
| `main` branch @ sha | **`e5999fe`** (`e5999fedca4d5ee5092090378a2fd333b095f424`) |
| Prod Railway env mutated this audit | **NO** (names listed only; no writes) |

---

## Owner decisions needed (max 5)

1. **Shared Supabase for v1:** Keep shared project after RLS/privilege lockdown, **or** split staging/prod DBs before promote?
2. **RLS strategy:** Enable RLS + policies for public-read content / lock PII, **or** revoke PostgREST grants and treat Supabase as Django-only Postgres?
3. **Prod Railway parity:** Approve copying which staging vars to production? Confirm `SEED_ON_BOOT` must be **false** in prod?
4. **Prod workers:** Deploy `worker` + `telegram-worker` to production now, later, or never for v1?
5. **Launch SEO bar:** Block promote on sitemap/robots/OG, or allow soft-launch and ship SEO in a fast follow?

---

## Audit process notes

- Read-only: no drops, rotations, merges, or prod env writes.
- Supabase MCP briefly required re-auth; SQL used for inventory/RLS/grants only.
- Railway MCP OAuth does not return secret values; CLI used only to read **public** `GA4_MEASUREMENT_ID` / `FEATURE_GA4` / `DEBUG` / `SEED_ON_BOOT` and var **names**.
- GA4 Realtime API not queried (gtag not emitting; would be a false negative).

---

**END PHASE 6A AUDIT — PROD UNTOUCHED. READ-ONLY. WAITING FOR OWNER.**
