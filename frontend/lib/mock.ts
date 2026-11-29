/** Demo data — keeps every page fully rendered while infra is offline. */
import type {
  AgentLog, BillingInfo, Campaign, CredentialMeta, FunnelStage,
  Lead, LeadDetail, MetricsSummary, Pitch, WebhookEndpointMeta,
} from "./types";

const ago = (s: number) => new Date(Date.now() - s * 1000).toISOString();

const leads: Lead[] = [
  { id: "l1", campaign_id: "c1", linkedin_url: "https://linkedin.com/in/sarahlindqvist", corporate_email: "sarah@northwind.io", first_name: "Sarah", last_name: "Lindqvist", title: "VP of Operations", company_name: "Northwind Logistics", company_domain: "northwind.io", status: "replied", priority_score: 92, created_at: ago(82000) },
  { id: "l2", campaign_id: "c1", linkedin_url: "https://linkedin.com/in/marcusoreilly", corporate_email: "marcus@finchpay.com", first_name: "Marcus", last_name: "O'Reilly", title: "Head of Revenue Operations", company_name: "FinchPay", company_domain: "finchpay.com", status: "contacted", priority_score: 88, created_at: ago(70000) },
  { id: "l3", campaign_id: "c1", linkedin_url: "https://linkedin.com/in/priyaraman", corporate_email: "priya@stackline.dev", first_name: "Priya", last_name: "Raman", title: "CTO", company_name: "Stackline Systems", company_domain: "stackline.dev", status: "awaiting_approval", priority_score: 95, created_at: ago(54000) },
  { id: "l4", campaign_id: "c1", linkedin_url: "https://linkedin.com/in/danielkessler", corporate_email: "dkessler@meridianmfg.com", first_name: "Daniel", last_name: "Kessler", title: "Director of Digital Transformation", company_name: "Meridian Manufacturing", company_domain: "meridianmfg.com", status: "queued", priority_score: 81, created_at: ago(40000) },
  { id: "l5", campaign_id: "c2", linkedin_url: "https://linkedin.com/in/amynakamura", corporate_email: "amy@helixhealth.ai", first_name: "Amy", last_name: "Nakamura", title: "COO", company_name: "Helix Health", company_domain: "helixhealth.ai", status: "pitch_ready", priority_score: 90, created_at: ago(32000) },
  { id: "l6", campaign_id: "c2", linkedin_url: "https://linkedin.com/in/tomashavel", corporate_email: "tomas@brightforge.io", first_name: "Tomas", last_name: "Havel", title: "VP Engineering", company_name: "BrightForge", company_domain: "brightforge.io", status: "analyzed", priority_score: 77, created_at: ago(21000) },
  { id: "l7", campaign_id: "c2", linkedin_url: "https://linkedin.com/in/elenavolkov", corporate_email: "elena@quantumretail.co", first_name: "Elena", last_name: "Volkov", title: "Head of E-commerce", company_name: "Quantum Retail", company_domain: "quantumretail.co", status: "enriched", priority_score: 84, created_at: ago(14000) },
  { id: "l8", campaign_id: "c1", linkedin_url: "https://linkedin.com/in/jameswhitfield", corporate_email: "james@crestpointcapital.com", first_name: "James", last_name: "Whitfield", title: "Managing Partner", company_name: "Crestpoint Capital", company_domain: "crestpointcapital.com", status: "converted", priority_score: 97, created_at: ago(200000) },
  { id: "l9", campaign_id: "c2", linkedin_url: "https://linkedin.com/in/luciamendez", corporate_email: "lucia@auroraenergy.es", first_name: "Lucia", last_name: "Mendez", title: "Head of Innovation", company_name: "Aurora Energy", company_domain: "auroraenergy.es", status: "scraping", priority_score: 73, created_at: ago(6000) },
  { id: "l10", campaign_id: "c2", linkedin_url: null, corporate_email: "ops@blueridgestaffing.com", first_name: "Robert", last_name: "Chen", title: "Operations Director", company_name: "Blue Ridge Staffing", company_domain: "blueridgestaffing.com", status: "paused", priority_score: 61, created_at: ago(120000) },
];

const leadDetails: Record<string, LeadDetail> = {
  l3: {
    ...leads[2],
    intelligence: {
      tech_stack: ["React", "Next.js", "AWS", "Python", "FastAPI", "Stripe", "HubSpot"],
      news_signals: [
        { headline: "Stackline Systems raises $18M Series A to modernize freight APIs", url: "#", published_at: ago(86400 * 6), category: "funding", snippet: "The round was led by Cascade Ventures and will fund expansion of the engineering team." },
        { headline: "Stackline launches real-time shipment tracking v2", url: "#", published_at: ago(86400 * 21), category: "product_launch", snippet: "New tracking surface exposes GraphQL endpoints to enterprise customers." },
      ],
      identified_gaps: [
        { gap_type: "missing_ai_workflow", title: "Manual lead qualification in sales ops", description: "Job posting for 'Sales Operations Analyst' lists manual CRM data review as a core duty — a textbook case for LLM-based triage.", quantified_impact: "~15 hrs/week of analyst time", confidence: 0.87, verified: true, evidence: [{ claim: "Manual CRM review is a listed job duty", source_excerpt: "responsibilities include daily manual review of inbound leads in HubSpot" }] },
        { gap_type: "tech_gap", title: "No event streaming layer", description: "Stack detected REST + polling only; shipment tracking v2 still relies on client polling despite real-time positioning.", quantified_impact: "latency ceiling on flagship feature", confidence: 0.74, verified: true, evidence: [{ claim: "Tracking v2 exposes only request/response GraphQL", source_excerpt: "tracking v2 exposes GraphQL endpoints to enterprise customers" }] },
      ],
      scraped_at: ago(3600),
    },
  },
  l1: {
    ...leads[0],
    intelligence: {
      tech_stack: [".NET", "Azure", "Salesforce", "WordPress"],
      news_signals: [
        { headline: "Northwind Logistics expands to Baltic corridor", url: "#", published_at: ago(86400 * 3), category: "press_release", snippet: "Expansion adds 40 drivers; ops team scaling headcount." },
      ],
      identified_gaps: [
        { gap_type: "ops_inefficiency", title: "Spreadsheet-driven dispatch reconciliation", description: "Ops team reconciles carrier invoices via exported spreadsheets per a recent process post by the VP.", quantified_impact: "error-prone close cycle, est. 2 days/mo", confidence: 0.81, verified: true, evidence: [{ claim: "Reconciliation is manual", source_excerpt: "we still reconcile weekly carrier invoices in exported sheets" }] },
      ],
      scraped_at: ago(7200),
    },
  },
};

const campaigns: Campaign[] = [
  { id: "c1", name: "Ops Leaders — Logistics & Freight", status: "active", target_icp_json: { roles: ["VP Operations", "COO"], industries: ["Logistics"], geographies: ["US", "EU"] }, linkedin_daily_cap: 18, email_daily_cap: 50, created_at: ago(86400 * 14), lead_count: 6 },
  { id: "c2", name: "CTO / VP Eng — SaaS 50–500 FTE", status: "active", target_icp_json: { roles: ["CTO", "VP Engineering"], industries: ["SaaS"], company_size_min: 50, company_size_max: 500 }, linkedin_daily_cap: 18, email_daily_cap: 50, created_at: ago(86400 * 9), lead_count: 4 },
  { id: "c3", name: "FinServ Digital Transformation", status: "paused", target_icp_json: { roles: ["Director"], industries: ["Financial Services"] }, linkedin_daily_cap: 15, email_daily_cap: 40, created_at: ago(86400 * 30), lead_count: 0 },
];

const pitches: Pitch[] = [
  {
    id: "p1", lead_id: "l3", step: 1, channel: "linkedin_connect",
    subject: null,
    icebreaker_text: "Priya — congrats on the Series A. The tracking v2 GraphQL launch reads like a serious infra bet.",
    gap_observation_text: "Noticed the ops posting still lists manual HubSpot lead review — roughly 15 hrs/week of analyst time that an LLM triage layer could absorb.",
    cta_text: "I put together a 3-page automation audit specific to Stackline's stack — worth a skim?",
    full_body_text: "Priya — congrats on the Series A. The tracking v2 GraphQL launch reads like a serious infra bet.\n\nNoticed the ops posting still lists manual HubSpot lead review — roughly 15 hrs/week of analyst time that an LLM triage layer could absorb.\n\nI put together a 3-page automation audit specific to Stackline's stack — worth a skim?",
    dispatch_status: "pending_approval", scheduled_for: null, created_at: ago(3000),
    lead_name: "Priya Raman", company_name: "Stackline Systems",
  },
  {
    id: "p2", lead_id: "l5", step: 1, channel: "cold_email",
    subject: "Helix Health — intake automation gap",
    icebreaker_text: "Amy — saw Helix's announcement on expanding clinic partnerships; scaling intake that fast usually strains ops.",
    gap_observation_text: "Your careers page lists 4 openings for manual patient-intake coordinators — a signal intake triage is still human-routed.",
    cta_text: "Happy to send over a 2-min demo of the intake automation we built for a similar provider — interested?",
    full_body_text: "Amy — saw Helix's announcement on expanding clinic partnerships; scaling intake that fast usually strains ops.\n\nYour careers page lists 4 openings for manual patient-intake coordinators — a signal intake triage is still human-routed.\n\nHappy to send over a 2-min demo of the intake automation we built for a similar provider — interested?",
    dispatch_status: "pending_approval", scheduled_for: null, created_at: ago(5400),
    lead_name: "Amy Nakamura", company_name: "Helix Health",
  },
];

const agentLogs: AgentLog[] = [
  { id: "a1", agent: "agent_4_sentiment", level: "warn", message: "Reply classified 'positive' (94%) — sequence paused in 0.84s, 2 sends cancelled", meta: {}, created_at: ago(90) },
  { id: "a2", agent: "agent_3_pitch_synthesis", level: "success", message: "Pitch synthesized (awaiting HITL approval)", meta: {}, created_at: ago(240) },
  { id: "a3", agent: "agent_2_gap_identifier", level: "success", message: "Gap analysis complete: 3 verified findings (1 rejected — no source evidence)", meta: {}, created_at: ago(420) },
  { id: "a4", agent: "agent_1_profiler", level: "success", message: "Enriched: 7 tech signals, 2 news items, 14 vectors", meta: {}, created_at: ago(610) },
  { id: "a5", agent: "agent_1_profiler", level: "info", message: "Ingesting profile + domain for Stackline Systems", meta: {}, created_at: ago(700) },
  { id: "a6", agent: "agent_4_sentiment", level: "info", message: "Daily cap reached — deferred dispatch", meta: {}, created_at: ago(1800) },
];

const credentials: CredentialMeta[] = [
  { id: "v1", kind: "linkedin_session", label: "unipile_account", created_at: ago(86400 * 20), last_rotated_at: ago(86400 * 5) },
  { id: "v2", kind: "smtp", label: "primary-smtp", created_at: ago(86400 * 20), last_rotated_at: null },
  { id: "v3", kind: "api_key", label: "resend", created_at: ago(86400 * 18), last_rotated_at: null },
];

const endpoints: WebhookEndpointMeta[] = [
  { id: "w1", url: "https://hooks.slack.com/services/T0/B0/xxx", provider: "slack", subscribed_events: ["positive_reply", "booked_call"], is_active: true },
];

export const mock = {
  summary: {
    leads_processed: 1247, pitches_sent: 864, open_rate: 61.4, reply_rate: 14.2,
    positive_replies: 38, booked_calls: 11, credits_remaining: 4320,
  } satisfies MetricsSummary,
  funnel: [
    { stage: "Ingested", count: 1420 }, { stage: "Enriched", count: 1247 },
    { stage: "Contacted", count: 864 }, { stage: "Replied", count: 123 },
    { stage: "Converted", count: 11 },
  ] satisfies FunnelStage[],
  leads, leadDetails, campaigns, pitches, agentLogs, credentials, endpoints,
  billing: {
    plan_tier: "enterprise", credit_balance: 4320, stripe_customer_id: "cus_demo", usage_30d: 1680,
  } satisfies BillingInfo,
};
