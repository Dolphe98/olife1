# Roadmap — Phased delivery

Phase 1 = this branch (`phase-1-plan`): docs only.  
No production code until owner replies **`APPROVE BUILD`**.

---

## Phase 1 — Audit + Spec + Plan _(current)_

**Deliverables:** `docs/*` plans, `.cursor/rules`, `.env.example`, branch `phase-1-plan` (not merged).

**Acceptance criteria**

- [x] Live site + repo audited; SSL diagnosed
- [x] Architecture, agents, data model, design, migration URL map written
- [x] Setup checklists for Supabase + GA4
- [x] Brand manifesto in `docs/BRAND.md`
- [ ] Owner reviews docs
- [ ] Owner executes SSL DNS checklist (`SSL_FIX.md`)
- [ ] Owner replies **APPROVE BUILD** to unlock Phase 2+

---

## Phase 2 — Scaffold (extend Django)

**Work**

- Add `/healthz`; `railway.toml` healthcheck; staging service + `staging.olife1.com`
- Supabase `DATABASE_URL`; stop relying on sqlite in prod; harden Procfile (no dangerous prod re-seed)
- Move Django admin → `/django-admin/`; reserve `/admin/` for CRM shell stub
- Feature flags module; allauth Google plumbing **OFF**
- `ContactMessage` + email; remove WhatsApp CTAs; newsletter → `Subscriber`
- `config/llm.yaml` + empty `agents/` package skeleton (no full graph yet)
- Audit log writer helper; `.github/workflows` optional check

**Acceptance**

- [ ] Staging deploys from `staging` branch; `/healthz` 200
- [ ] Prod still stable; SSL green on apex
- [ ] Supabase migrations apply on staging
- [ ] Contact/newsletter persist in DB
- [ ] No secrets committed

---

## Phase 3 — Agents (LangGraph)

**Work**

- Implement graph + agents per `AGENTS.md`
- Worker service on Railway
- Commands parser (web console stub OK before Chat)
- Staging autonomy after APPROVE BUILD; prod gated

**Acceptance**

- [ ] `/plan` and `/build` produce real PRs to `staging`
- [ ] `/preview` returns staging URL; QAInspector smoke passes
- [ ] Audit entries written for deploys
- [ ] LLM adapter works with Gemini Flash + one fallback provider configured

---

## Phase 4 — CRM (`/admin`)

**Work**

- Read-only KPI dashboard: GA4 traffic, top posts, pipeline status, deploy health
- Comment moderation queue (flagged first)
- Contact inbox UI

**Acceptance**

- [x] Staff user sees GA4 widgets (or clear empty state) — Phase 4-2
- [x] Pipeline + last deploy visible — Phase 4-1
- [x] `/django-admin/` still available
- [x] Public site unaffected if GA4 fails

### Phase 4-3 (optional follow-up)

- [ ] Failed-job rate (24h) trend KPI on CRM dashboard — see `docs/FAILURES_DIAGNOSIS.md`

---

## Phase 5 — Command control surface (Telegram + admin console) — COMPLETE (Telegram primary)

**Locked:** Personal Gmail only — **no Google Chat**. Plain text commands only (no cards/buttons).

**Work**

- [x] Telegram bot transport + `telegram_worker` management command
- [x] Railway staging service `telegram-worker` Online @ staging tip (`6a1a501`)
- [x] Auth whitelist + rate limit; deploy/rollback `PENDING_CONFIRM` + `/confirm`
- [ ] Staff `/admin/commands/` fully wired to shared router (CRM stub remains — backup transport follow-up)
- Wire `APPROVE DEPLOY` / `ROLLBACK` / `/pause` through both transports (Telegram path live; web console follow-up)

**Acceptance**

- [x] Telegram primary live: polling + authorized chat; see `docs/TELEGRAM_SETUP.md`
- [ ] Owner smoke 5/5 evidenced in DB (`created_by LIKE 'telegram:%'`) — re-run `/plan`→`/status`→`/cancel` if empty
- [ ] Every command also on `/admin/commands/`
- [x] Prod deploy gated (prod untouched; APPROVE DEPLOY required)
- [ ] `/pause` interrupts in-flight graph (verify under load)
- [x] No Google Chat code paths or Chat-only UI primitives

---

## Phase 6 — Migration + launch

**Work**

- Content migration from old site — execute `MIGRATION_REPORT.md` (slugs, Media→Storage, 301s)
- SEO suite live; Podcast/Store stubs; design polish per `DESIGN.md`
- Remove Formspree; enable flags intentionally
- **RLS re-application** on all `sitepages_*` content and intake tables (deferred from Phase 3)
- **GA4 tracking install on prod** (Measurement ID + property; CRM credentials parity)
- **Secrets rotation** before launch: `GITHUB_TOKEN`, `TELEGRAM_BOT_TOKEN` (BotFather `/revoke` if needed), Django `SECRET_KEY`, Supabase keys as scheduled
- **Drop unused legacy tables** after migration verification
- **Set Supabase env vars on Railway production** before APPROVE DEPLOY (staging already has `DATABASE_URL` + Supabase keys — production must match)
- **Media:** migrate `static/images/` → Supabase Storage; WhiteNoise local images only until then
- **APPROVE DEPLOY gate:** all above verified → prod promote → post-launch `/report`

**Acceptance**

- [ ] All old `/blog/<id>/` URLs 301 to slugs
- [ ] www→apex 301; SSL valid
- [ ] Content counts match report; images on Supabase
- [ ] Railway **production** env has Supabase `DATABASE_URL` (+ storage keys) parity with staging
- [ ] RLS re-applied on all `sitepages_*` content and intake tables
- [ ] GA4 live on prod; secrets rotated; legacy tables dropped or documented keep
- [ ] Launch checklist signed in audit log
- [ ] Owner replies **APPROVE DEPLOY** only after gate items above

### Phase 6D — Prod env setup _(closed 2026-11-30)_

- Production `web` only (no worker / telegram-worker on prod)
- Copied staging/web vars → prod; overrides: new `SECRET_KEY`, `SEED_ON_BOOT=false`, `DEBUG=false`, apex hosts/CSRF, `FEATURE_STORE=false`, `GEMINI_MODEL=gemini-3.5-flash`, `FEATURE_GA4=true`
- Full Supabase `DATABASE_URL` on old `main` @ `e5999fe` **crashes** (seed expects `sitepages_blogpost`; shared DB has `sitepages_post`)
- **Interim restore:** prod ran sqlite until 6E (`ALLOW_SQLITE=true`, no DB URLs)

### Phase 6E — Launch _(closed 2026-11-30)_

- `APPROVE DEPLOY` → staging→main PR #38 / follow-up #40
- Prod: `DATABASE_URL`+`DIRECT_URL` re-attached, `ALLOW_SQLITE=false`, GitHub autodeploy on `main`
- Live: `https://olife1.com/` 200 · `/healthz` 200 · `/ping/` → `0c07263`
- Rollback: `git revert` merge commit(s) on `main` → Railway auto-deploy

### Phase 6F — Post-launch cleanup _(deferred)_

- Remove `DJANGO_SECRET_KEY` from staging Railway env (dead legacy — settings reads `SECRET_KEY` only)
- Delete `docs/AUTODEPLOY_TEST.md` (6C autodeploy probe file)
- Decide real `STORE_URL` when shop exists, then flip `FEATURE_STORE=true` on prod (launch ships `FEATURE_STORE=false`)
- OG tags (`og:title`, `og:description`, `og:image`) — week 1 post-launch

---

## Cross-phase invariants

- `main` = production; `staging` = staging
- Secrets only on Railway / local `.env`
- Every deploy/rollback/schema/destructive action → `logs/audit/YYYY-MM-DD.md`
- Brand voice: `docs/BRAND.md`
- No Next.js / no separate SPA
