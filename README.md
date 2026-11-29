# CogniReach AI

Autonomous B2B outreach intelligence platform — a 4-agent cognitive engine that
scrapes prospects, identifies verified business gaps, synthesizes evidence-grounded
1-to-1 outreach, and self-pauses within 3 seconds of any reply.

## Architecture

```
┌────────────────────────────────────────────────────────────────┐
│ Next.js 15 (App Router) — dark-luxury command center            │
│  / · /login · /signup · /dashboard · /campaigns · /leads ·      │
│  /approvals · /settings · /privacy · /terms                     │
└──────────────┬─────────────────────────────────────────────────┘
               │ REST /api/v1 (JWT, tenant-scoped, rate-limited) + SSE
┌──────────────▼─────────────────────────────────────────────────┐
│ FastAPI (async) — modular routers                              │
│  auth · campaigns · leads · pitches(HITL) · analytics ·        │
│  providers(BYOK) · webhooks(in+out) · public(unsubscribe) ·    │
│  settings/billing                                              │
└──┬──────────┬───────────┬───────────┬───────────┬──────────────┘
   │          │           │           │           │
PostgreSQL   Redis      Qdrant     Stripe      Unipile/Resend/
 (RLS       (caps,     (per-tenant (plans +   Apify/Playwright
  multi-     Celery    vector      credits)   SMTP/Instantly
  tenant)    queues,   memory)               Apollo/PDL (BYOK)
             rate-limits)
   │
   └── Celery workers: scraping · reasoning · dispatch · monitor
        └── 4 agents: Profiler → Gap Analyst → Pitch Synth → Sentinel
```

## Safety rails (non-negotiable)

- **0% hallucination**: every gap/pitch claim must cite verbatim source text;
  `verify_citations()` strips ungrounded claims and rejects ungrounded pitches.
- **Circuit breaker**: inbound replies (webhook/IMAP) pause all pending sends
  for that lead within a 3-second SLA.
- **Humanized dispatch**: uniform random 180–480s delay between sends.
- **Daily caps**: ≤20 LinkedIn msgs/day, ≤50 emails/day per account (Redis-enforced).
- **HITL mode**: every pitch lands in the approval drawer unless autonomous mode
  is explicitly enabled.
- **Tenant isolation**: tenant-keyed tables + Postgres Row-Level Security +
  per-tenant AES-256-GCM (HKDF-derived) vault keys.
- **Auth hardening**: bcrypt hashing, Redis rate limits on all auth endpoints,
  15-min signed password-reset tokens, `/auth/me` session introspection.
- **CAN-SPAM/GDPR**: every outbound email carries a signed one-click
  unsubscribe link + RFC 8058 `List-Unsubscribe` headers; opt-outs cancel all
  pending sends for that lead instantly.

## Lead sources

CSV file upload or paste (fuzzy header auto-mapping, extra columns kept as lead
metadata) · JSON · LinkedIn search URL · inbound webhook ·
**licensed B2B providers (BYOK)**: Apollo.io and People Data Labs connectors
live now; ZoomInfo/Cognism reserved for enterprise contracts. Provider keys are
vaulted per-tenant — the data license stays with the customer.

## Growth surfaces

- **Reply inbox** (`/api/v1/inbox`) — every inbound reply lands in a unified
  inbox with sentiment labels and one-click AI-drafted responses.
- **Mailbox rotation** (`/api/v1/settings/mailboxes`) — connect N SMTP/Resend
  senders; dispatch picks the least-loaded healthy mailbox under its daily cap.
- **Email verification** — syntax + disposable-domain + MX check (optional
  ZeroBounce/NeverBounce paid pass) gates every cold email at dispatch.
- **Suppression list** — unsubscribes, bounces, complaints and manual blocks
  are enforced at ingest AND at send time.
- **Domain pre-flight** (`/api/v1/settings/domain-check`) — MX/SPF/DKIM/DMARC
  health check for the tenant's sending domain.
- **Sequences** — multi-step `sequence_json` with delays, deterministic A/B
  variants and **event-conditional branching**: each step can carry a
  `condition` (`opened`, `not_opened`, `clicked`, `not_clicked`, `no_reply`,
  `not_connected`, `bounced`, `always`) evaluated at dispatch time against
  engagement events; `fallback: true` is shorthand for `not_connected`.
  Per-step stats at `/api/v1/analytics/sequences`.
- **Deliverability dashboard** (`/api/v1/analytics/deliverability`) —
  per-mailbox bounce/reply rates and 30-day aggregate.
- **Team & RBAC** (`/api/v1/team`) — admin/member/viewer roles, email invites,
  role management; audit trail at `/api/v1/settings/audit`.
- **Public REST API** (`/api/public/v1`) — `crk_…` API keys (SHA-256 at rest)
  for leads, campaigns and stats.
- **MCP server** (`POST /mcp`) — JSON-RPC tools (`leads.list`, `leads.get`,
  `campaigns.list`, `stats.summary`) for agent integrations.
- **Compliance** — per-region basis checks (GDPR legitimate-interest EU/UK,
  CASL Canada, CAN-SPAM US) + `POST /api/v1/settings/data-subject/delete`
  right-to-erasure endpoint.
- **CRM sync** — HubSpot/Salesforce vault-backed lookup (dedup at ingest)
  and contact push on positive replies.
- **SSO** — SAML/OIDC stub at `GET /api/v1/settings/sso` (requires an IdP
  engagement to go live).
- **Tracking proxy** — set `tracking_domain` in tenant settings and outbound
  mail gets a 1×1 open pixel + click-redirect URLs on YOUR domain
  (`/api/v1/public/t/o/{pitch}.png`, `/t/c/{pitch}?u=…`), recording
  OPENED/CLICKED engagement events that also feed sequence conditions.
- **Stripe Tax** — `STRIPE_TAX_ENABLED=true` adds `automatic_tax` to both
  subscription and credit top-up checkout sessions (requires Tax enabled in
  the Stripe dashboard).
- **Visitor deanonymization** — `POST /api/public/v1/visitors` accepts
  RB2B/Clearbit-style payloads (company/domain/visitor_id/page), dedups,
  suppresses, creates the lead and queues enrichment.
- **Intent data** — `POST /api/v1/leads/{id}/intent` stores Bombora/G2-style
  surge signals on the lead dossier, bumps priority and feeds the Pitch
  Synthesizer prompt.
- **Chrome extension** (`extension/`) — Manifest V3 popup captures the open
  LinkedIn profile and submits it as a lead via the public API.
- **i18n** — `frontend/lib/i18n.tsx` provider with EN/ES dictionaries; locale
  switcher in the topbar, sidebar/nav translated.

## Quickstart (dev)

```bash
start.bat            # Windows: Docker Desktop + venv + migrations + all services
```

## Deploy (production)

```bash
cp deploy/.env.prod.example .env          # domains + POSTGRES_PASSWORD
cp backend/.env.example backend/.env      # app secrets
bash deploy/deploy.sh                     # builds, migrates, starts behind Caddy TLS
```

Full guide — DNS records, Stripe webhook, backups, security checklist:
[`deploy/README.md`](deploy/README.md)

or manually:

```bash
docker compose up -d postgres redis qdrant   # PG :5434, Redis :6380, Qdrant :6333
cd backend && cp .env.example .env   # fill keys
python -m venv venv && venv\Scripts\python -m pip install -r requirements.txt
venv\Scripts\python -m alembic upgrade head
venv\Scripts\python -m uvicorn app.main:app --reload --port 8010
venv\Scripts\python -m celery -A app.workers.celery_app:celery worker -Q scraping,reasoning,dispatch,monitor
venv\Scripts\python -m celery -A app.workers.celery_app:celery beat

cd ../frontend && npm install && npm run dev   # UI :3000
```

`stop.bat` tears down CogniReach processes/containers (volumes persist).

## Tests

```bash
venv\Scripts\python -m pip install -r requirements-dev.txt
venv\Scripts\python -m pytest tests/            # unit suite — no infra needed
RUN_INTEGRATION=1 pytest tests/test_integration.py   # live-stack tests
```

## Production deploy

```bash
docker compose -f docker-compose.prod.yml up -d --build
```

Production checklist before launch:
- Real `SECRET_KEY`, `VAULT_MASTER_KEY`, DB password (compose + `.env`)
- `APP_ENV=production` (prod compose sets this; disables docs + dev vault fallback)
- HTTPS termination (Caddy/Traefik/ALB) in front of `:3000` and `:8010`
- Real Stripe keys + price IDs, Resend/SMTP with verified domain + SPF/DKIM/DMARC
- Apollo/PDL keys are per-tenant (BYOK) — customers vault their own
- Sentry DSN for error tracking; Postgres backups for `pgdata` volume

## Layout

```
backend/app/
  agents/      4-agent cognitive core + orchestrator
  core/        vault (AES-256-GCM), JWT, caps, rate limiter
  models/      SQLAlchemy 2.0 — all tables incl. RLS'd tenant tables
  routers/     REST surface (auth, campaigns, leads, pitches, analytics,
               providers, webhooks, public, settings)
  services/    llm, vector store, scraper, proxy guard, linkedin, emailer,
               billing, credits, webhook engine, dedup, providers/
  workers/     celery app + tasks (scheduler, dispatcher, poller)
  tests/       unit suite + opt-in integration tests
alembic/       0001_initial — schema + RLS policies
frontend/
  app/         landing, auth pages, dashboard routes, legal pages
  components/  terminal, charts, drawer, wizard, auth shell/gate, ui
  lib/         typed api client (offline demo fallback), auth, types, mock
docker-compose.yml          dev stack
docker-compose.prod.yml     production stack (no mounts, restart policies)
```
