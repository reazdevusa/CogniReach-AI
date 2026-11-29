# CogniReach AI — User Manual & Help Guide

Authoring notes for Help & Manual: create **one topic page per numbered chapter**
below. "Before you begin" blocks map well to H2 prerequisites; the numbered
lists are the procedure steps; "If something goes wrong" maps to a
Troubleshooting sub-topic.

---

## Part 1 — Getting Started

### 1.1 Create your account

1. Open the app and choose **Sign up**.
2. Enter your name, work email, company name, and password, then submit.
3. Check your inbox for a verification email and click the link (or paste
   the code on the **Verify email** page). Unverified accounts can't send.
4. Sign in at **Login**. You're taken to the **Command Center**.

If you don't receive the email: use **Resend verification** on the login
page, and check spam. Password recovery is under **Forgot password** →
you'll get a reset link → set a new password on **Reset password**.

### 1.2 Complete onboarding (first-run checklist)

The app drives a checklist until the essentials are connected:

1. **Connect a mailbox** — Settings → Integrations → Mailboxes → add label,
   sender address, SMTP host/port, user, and app password. (Gmail/Office365
   need an *app password*, not your login password.)
2. **Set your sender identity** — From name, and your **postal address**
   (required by CAN-SPAM; it's appended to every footer automatically).
3. **Warm-up & caps** — set each mailbox's daily cap low (20–30/day) for new
   domains.
4. **(Optional) Calendar** — for auto-booking, paste a Google Calendar OAuth
   token or set your Calendly link in Settings.

### 1.3 Interface basics

- **Sidebar** = every feature. A green "agents OK" indicator at the bottom
  shows background workers are healthy.
- **Theme & language** — top bar: WHITE / SLATE / NIGHT themes, EN / ES.
- **Credit balance** — shown in Settings → Billing; enrichment, LLM pitch
  synthesis, and sends consume credits.
- **Ctrl+Enter** runs prompts on the orchestrator pages.

---

## Part 2 — Feature Guides (sidebar order, top to bottom)

### 2.1 Command Center

*What it is:* the home dashboard — pipeline health at a glance.

- **Active campaigns**, **Conversion funnel** (ingested → analyzed → pitched
  → sent → replied → booked), **Engagement velocity**, **Autonomous pipeline
  status**, **Payments / revenue**, and agent activity.
- **Use it to:** spot stalls (e.g., many pitches drafted but nothing sent →
  check mailbox caps or the Approval Drawer) and to confirm agents are
  running.

No configuration needed — it's read-only telemetry.

### 2.2 Campaigns

*What it is:* multi-week autonomous outreach sequences with ICP targeting.

**Create a campaign (wizard):**

1. Go to **Campaigns** → **New campaign**.
2. **Name** it (e.g., "Q4 — VP Ops, Logistics").
3. Define the **ICP filter**: Industries, Geographies, **Tech stack signals**
   (e.g., ".NET, HubSpot, legacy ERP"), company size, and **Disqualifying
   keywords** (e.g., "student, intern, competitor").
4. Add **sources**: paste a LinkedIn people-search URL and/or enable
   **webhook ingestion** for your lead source.
5. Set **send window** (start/end dates), **timezone**, and daily
   **Email / LinkedIn caps**.
6. Finish — the campaign enqueues prospect discovery, and leads flow
   through scoring → pitch drafting → **Approval Drawer** → dispatch.

**Ongoing operation:** monitor on the campaign's page; pause/resume from
the campaign card. Replies pause that lead's sequence automatically
(circuit breaker).

### 2.3 Prospect Scout

*What it is:* finds real companies/contacts matching a brief — crawls sites,
directories, and job boards; extracts published emails, phones, LinkedIn
profiles; scores "need signals"; drafts invitation letters.

**Run a discovery:**

1. Open **Prospect Scout** → fill the run form:
   - **Run name** (label), **Industries**, **Geographies**, **Keywords**.
   - **Any need score** (minimum pain-signal threshold), **Size max**,
     **Max results**, provider toggles (e.g., People Data Labs).
   - Optional: paste a directory/board URL (e.g., a member directory) — the
     agent follows every company link, resolves names→domains, and hunts
     published contacts on each.
2. Start the run → it processes in the background; results appear in the
   prospects grid with **Found** sources, **Need** signals, contact data.
3. Per prospect: open the detail → view **Detected need signals**, the
   drafted **Invitation letter**, then **Save recipient** or **Send to**
   (routes into a campaign sequence).

**Tips:** results persist in a 7-day contact cache per domain — re-runs are
instant. Domains that publish nothing are remembered, not re-scanned.

### 2.4 Marketplace

*What it is:* B2B buy/sell board with semantic matchmaking. Active listings
are visible across all workspaces; only owners can edit.

**Browse & search:**
1. Tabs: **Sell offerings** / **Buy requests** / **My deals**.
2. Use the **semantic search** bar (meaning, not just keywords) and the
   category filter; **Prev/Next** paginate.

**Create a listing:**
1. **New marketplace listing** → choose Buy or Sell → Title, Category,
   Description ("What are you offering or looking for?"), **Pricing model**,
   **Company name/domain**, **Target buyer profile** (optional).
2. Save — an embedding is generated so AI matching finds it.

**AI Smart Match & inquiries:**
1. On any listing, click **AI Smart Match** → ranked counter-parties with
   scores.
2. Click **Inquire** on a match (optional message) → creates a deal visible
   under **My deals** to both parties. Track status: inquiry → negotiating →
   closed_won.

### 2.5 Growth Engine

*What it is:* an AI business advisor — it matches *your business
description* against the marketplace and the shared company-intelligence
moat, then produces ranked opportunity cards with a reason, a recommended
action, and a suggested pitch.

**Daily flow:**
1. Top card: write/update **your business profile** (what you sell, who you
   want to reach) → Save.
2. Click **Analyze** — the progress bar runs while the engine embeds your
   profile and scores every candidate.
3. Review the ranked cards: match score, **match reason**, **recommended
   action**, **suggested pitch**.
4. Per card: **Connect** (opens an inquiry), **AI Pitch** (view/copy),
   **Save** or **Dismiss** (dismissed items stay dismissed on re-runs).

**Grow the moat:** the *Company intelligence* card — type any domain →
**Enrich** → its public site is crawled (tech stack, industry, headcount,
summary) and stored. More moat rows = better matches.

### 2.6 Prompt Orchestrator

*What it is:* free-form intent in, ranked matches out — no forms.

1. Click a quick pill (**Find developers / Get funding / Find B2B clients /
   Source vendors**) or type your own multi-line prompt (any language —
   English, Bangla, etc.).
2. **Ctrl+Enter** or Run → the **live reasoning terminal** streams steps:
   classify → parameters (role/geo/skills/budget/urgency) → embed → search
   → rank.
3. The **match grid** shows each result with score %, background intel, and
   CTA: **Connect / Generate AI pitch / Export**.
4. Past prompts are listed below for re-runs.

Honest scoring: with the LLM quota exhausted the engine falls back to
rule-based classification — scores are lower but real.

### 2.7 Universal Engine (autonomous director)

*What it is:* one box — give it your product URL and a goal; it profiles
the product, finds targets, drafts and sends outreach, watches replies, and
books meetings.

**Execute a run:**

1. **Project URL** (optional): your product page, GitHub repo, or domain —
   the engine scrapes it to build the ICP.
2. **Prompt**: e.g., "Find pre-seed VCs for my app", "Hire senior React
   Native developers", "Find B2B buyers for my product". Preset pills fill
   this.
3. *(Optional)* expand **Calendar connection** → paste a Google Calendar
   OAuth token → enables auto-booking with Meet links.
4. **Execute** (or Ctrl+Enter).

**Watch it work:** the terminal streams Profiler → Searcher → Pitcher →
Booker events with an elapsed timer. A "queued behind another run" hint
appears if the worker is busy — this is normal; steps appear as they log.

**Act on targets (per card):**

| Target state | Button | What happens |
|---|---|---|
| No email | **Find email** | Deep-scans the target domain (cached 7d) for published addresses |
| Has email | **Send pitch** | Sends via your connected mailbox (suppression-checked) |
| Has email | **Open in mail** | Opens your mail app with the full draft prefilled — always works |
| sent / replied | **Book call** | Picks your next free calendar slot, sends a Meet invite, logs it |
| replied | — | Sequence auto-paused; positive replies auto-book if calendar connected |

- **Booked Meetings tab:** all auto-booked calls with Meet links and status.
- **Pipeline stats bar:** targets / sent / replied / booked counts.

**Errors you'll see and what they mean:** "No connected mailbox" → connect
one under Integrations, or use Open in mail. "No calendar connected" →
paste a Google token or set a Calendly link. "No contact email" → run Find
email first.

### 2.8 Lead Intelligence

*What it is:* the enrichment feed — every lead (CSV, provider, scout) with
scores, dossiers, pitches, and meeting lifecycle.

- **Search** by name/company/email/title; filter by **Status**.
- Open a lead → score, detected signals, generated pitches, timeline
  (ingested → scored → pitched → sent → replied → **Meeting**:
  scheduled/attended/no-show/deal closed).
- **Cancel** a meeting or mark outcome from the lifecycle controls.

### 2.9 Approval Drawer

*What it is:* the human-in-the-loop gate — nothing sends unreviewed unless
auto-approve is on.

1. Pending pitches queue here with lead context and the full draft.
2. Per item: **Approve** (enters dispatch queue) / **Reject** (kills it,
   recorded) / edit then approve.
3. Approved pitches dispatch inside the campaign's send window and mailbox
   caps.

### 2.10 Reply Inbox

*What it is:* unified inbox for prospect replies with AI-drafted responses.

- Replies arrive via IMAP polling (every 60s) — sentiment is classified
  (interested / question / objection / unsubscribe) and the lead's sequence
  pauses instantly.
- Open a thread → read the exchange → type **Your reply** or click the
  agent-draft button (grounded in the lead's dossier) → send.
- Unsubscribe/complaint replies auto-add the address to suppression.

### 2.11 Deliverability

*What it is:* sending health — DNS pre-flight, mailbox quotas, per-step stats.

1. **Domain pre-flight:** enter your sending domain → checks **SPF, DKIM,
   DMARC, MX** → green/red per record with the fix text shown.
2. **Mailbox health:** per-mailbox sends today vs daily cap, bounce/complaint
   posture.
3. **Sequence step performance:** per step & variant — Sent / Opened /
   Replied / reply rate — use it to prune weak steps.

### 2.12 Settings — Integrations & Billing

*What it is:* all connections, keys, compliance, plan.

- **Mailboxes:** add/rotate senders — label, address, SMTP host/port, user,
  app password, **daily cap**, From name. Multiple mailboxes round-robin.
- **Credentials vault:** provider API keys (Apollo/PDL/etc.) — *encrypted on
  write, never displayed again*.
- **API keys:** create scoped keys (`marketplace:read`, `intent:write`,
  `universal:write`…) for the public API/SDKs — header `X-CogniReach-API-Key`.
- **Webhooks:** outbound endpoints (e.g., Slack) for events.
- **Suppression list:** emails or whole domains that must never be mailed —
  enforced at send time automatically.
- **Compliance:** postal address (appears in every footer), proxies
  (`http://user:pass@host:port`, one per line) for scraping.
- **Calendar:** Calendly link or Google token for auto-booking.
- **Billing:** current plan, credit balance, Stripe customer portal.
- **Team:** invite members; roles gate sensitive actions.

---

## Part 3 — How the platform protects you

- **Circuit breaker:** any reply, unsubscribe, bounce, or complaint pauses
  that contact's sequence in seconds — no follow-ups go out.
- **Suppression:** checked at every send — manually added, auto-added on
  unsubscribe, and honored by every module (campaigns, universal engine,
  SDK).
- **Compliance footer:** every sent email carries From-name, postal address,
  and one-click List-Unsubscribe headers — automatic, not optional.
- **Caps & windows:** per-mailbox daily caps and campaign send windows are
  hard limits; the dispatcher queues beyond them rather than bursting.
- **Honesty:** the engine never invents emails or companies — a target with
  no published contact stays email-less until Find email discovers one.

## Part 4 — Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| "Your session has expired" | Login tokens last 60 min | Sign in again |
| Pitches stuck in "pending" | No mailbox connected / caps hit | Settings → Mailboxes |
| Universal run: "no connected mailbox" | No sender configured | Connect mailbox, or use **Open in mail** |
| "No calendar connected" | No Google token/Calendly link | Universal input drawer or Settings |
| Low match scores | LLM quota exhausted → rule fallback | Top up the AI provider key; scores sharpen automatically |
| "Nothing published" from Find email | Domain genuinely hides contacts | Correct outcome — try another target or import a list |
| Engine "working…" with no steps | Worker busy/queued | Wait — elapsed timer + hint show; steps appear as logged |
| Deliverability red flags | SPF/DKIM/DMARC missing | Copy the fix text shown into your DNS provider |

## Part 5 — Glossary

- **Moat** — the shared company-intelligence database the engine matches
  against; grows with every enrichment.
- **Circuit breaker** — the instant-pause rule on replies/unsubs.
- **ICP** — Ideal Customer Profile: industries, geos, tech stack, roles.
- **Progress events** — the live terminal lines every orchestration run
  streams (queued → classified → searched → pitched → dispatched → done).
