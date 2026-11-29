/** Typed API client. Falls back to a client-side demo store when the backend
 * is unreachable or an entity only exists in demo data — so every page and
 * every button works during development without infra. */
import type {
  Meeting, OnboardingChecklist, RevenueOut,
  AgentLog, ApiKey, ApiKeyCreated, AuditLogEntry, BillingInfo, Campaign,
  CredentialMeta, DeliverabilityReport, DiscoveryRun, DiscoveryRunIn,
  DomainCheck, FunnelStage,
  BookedMeeting, CompanyIntel, GrowthRecommendation, InboxMessage,
  IntentMatch, IntentPrompt, Lead, LeadDetail, ListingPage,
  TargetMatch, UniversalPipeline,
  Mailbox, MarketplaceDeal, MarketplaceListing, MeResponse, MetricsSummary,
  Pitch, Prospect, ProspectStats, ProviderInfo, SequenceStepStat,
  SuppressionEntry, TeamInvite, TeamMember, TokenResponse,
  WebhookEndpointMeta,
} from "./types";
import { mock } from "./mock";

const BASE = "/api/backend";

function token(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("cr_token");
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const hadToken = !!token();
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(hadToken ? { Authorization: `Bearer ${token()}` } : {}),
      ...(init?.headers ?? {}),
    },
  });
  // A 401 on an authenticated call is an expired session, not a bad
  // password — clear the token and send the user back to sign in.
  if (res.status === 401 && hadToken && !path.startsWith("/auth/")) {
    localStorage.removeItem("cr_token");
    window.location.href = "/login";
  }
  if (!res.ok) throw new Error(await friendlyError(res));
  return res.json() as Promise<T>;
}

/** Turn FastAPI error responses into human-readable messages instead of
 * leaking raw `401 {"detail":"Invalid credentials"}` blobs into the UI. */
async function friendlyError(res: Response): Promise<string> {
  let detail = "";
  try {
    const body = await res.json();
    if (typeof body?.detail === "string") detail = body.detail;
    else if (Array.isArray(body?.detail))
      detail = body.detail.map((d: { msg?: string }) => d?.msg ?? "").filter(Boolean).join("; ");
    else if (typeof body?.message === "string") detail = body.message;
  } catch { /* non-JSON body */ }

  const d = detail.toLowerCase();
  if (res.status === 401)
    return d.includes("invalid credentials")
      ? "Incorrect email or password."
      : "Your session has expired — please sign in again.";
  if (res.status === 409 && d.includes("email"))
    return "That email is already registered — try signing in instead.";
  if (res.status === 429)
    return "Too many attempts — please wait a moment and try again.";
  if (res.status === 403)
    return "You don't have permission to do that.";
  if (res.status === 404)
    return "That record no longer exists — refresh and try again.";
  if (detail) return detail;
  if (res.status >= 500)
    return "Something went wrong on our side — please try again.";
  return `Request failed (${res.status})`;
}

/** Authenticated file download — fetch as blob then trigger a browser save. */
async function downloadFile(path: string, filename: string): Promise<void> {
  const res = await fetch(`${BASE}${path}`, {
    headers: token() ? { Authorization: `Bearer ${token()}` } : {},
  });
  if (!res.ok) throw new Error(await friendlyError(res));
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

async function tryOr<T>(fn: () => Promise<T>, fallback: T | (() => T)): Promise<T> {
  try {
    return await fn();
  } catch {
    return typeof fallback === "function" ? (fallback as () => T)() : fallback;
  }
}

// ---------------------------------------------------------------------------
// Demo store — mutations land here when the API can't serve the entity.

const demoPitches = new Map<string, Pitch>(mock.pitches.map((p) => [p.id, { ...p }]));
const demoCampaigns = new Map<string, Campaign>(mock.campaigns.map((c) => [c.id, { ...c }]));
const demoCredentials = mock.credentials.map((c) => ({ ...c }));
const demoEndpoints = mock.endpoints.map((e) => ({ ...e }));
const demoBilling = { ...mock.billing };
let demoLedger = 0;

function mutatePitch(id: string, fn: (p: Pitch) => void): Pitch {
  const p = demoPitches.get(id);
  if (!p) throw new Error("Pitch not found");
  fn(p);
  return { ...p };
}

// ---------------------------------------------------------------------------

export const api = {
  // auth — real endpoints only, no demo fallback
  login: (body: { email: string; password: string }) =>
    req<TokenResponse>("/auth/login", { method: "POST", body: JSON.stringify(body) }),
  register: (body: { company_name: string; email: string; password: string; full_name: string }) =>
    req<TokenResponse>("/auth/register", { method: "POST", body: JSON.stringify(body) }),
  me: () => req<MeResponse>("/auth/me"),
  forgotPassword: (email: string) =>
    req<{ ok: boolean }>("/auth/forgot-password", { method: "POST", body: JSON.stringify({ email }) }),
  resetPassword: (token: string, password: string) =>
    req<{ ok: boolean }>("/auth/reset-password", { method: "POST", body: JSON.stringify({ token, password }) }),
  verifyEmail: (token: string) =>
    req<{ verified: boolean; trial_credits: number }>(
      "/auth/verify-email", { method: "POST", body: JSON.stringify({ token }) }),
  resendVerification: () =>
    req<{ ok: boolean }>("/auth/resend-verification", { method: "POST" }),

  // activation checklist
  onboardingChecklist: () =>
    tryOr(() => req<OnboardingChecklist>("/onboarding/checklist"),
          { steps: [], done_count: 0, total: 0, dismissed: true }),
  dismissChecklist: () =>
    tryOr(() => req<{ dismissed: boolean }>("/onboarding/checklist/dismiss", { method: "POST" }),
          { dismissed: true }),

  // analytics
  summary: () => tryOr(() => req<MetricsSummary>("/analytics/summary"), () => ({
    ...mock.summary, credits_remaining: demoBilling.credit_balance,
  })),
  funnel: () => tryOr(() => req<FunnelStage[]>("/analytics/funnel"), mock.funnel),
  agentLogs: () => tryOr(() => req<AgentLog[]>("/analytics/agent-logs?limit=60"), mock.agentLogs),

  // leads
  leads: (params = "") => tryOr(() => req<Lead[]>(`/leads${params}`), mock.leads),
  exportLeadsCsv: () => downloadFile("/leads/export.csv", "cognireach-leads.csv"),
  leadDetail: (id: string) =>
    tryOr(() => req<LeadDetail>(`/leads/${id}`), () => ({
      ...(mock.leads.find((l) => l.id === id) ?? mock.leads[0]),
      intelligence: mock.leadDetails[id]?.intelligence ?? null,
    })),

  // campaigns
  campaigns: () => tryOr(() => req<Campaign[]>("/campaigns"), () => [...demoCampaigns.values()]),
  createCampaign: (body: Record<string, unknown>) =>
    tryOr(() => req<Campaign>("/campaigns", { method: "POST", body: JSON.stringify(body) }), () => {
      const c: Campaign = {
        id: crypto.randomUUID(),
        name: (body.name as string) ?? "Untitled campaign",
        status: "draft",
        target_icp_json: (body.target_icp as Record<string, unknown>) ?? {},
        linkedin_daily_cap: (body.linkedin_daily_cap as number) ?? 18,
        email_daily_cap: (body.email_daily_cap as number) ?? 50,
        created_at: new Date().toISOString(),
        lead_count: 0,
      };
      demoCampaigns.set(c.id, c);
      return c;
    }),
  launchCampaign: (id: string) =>
    tryOr(() => req<Campaign>(`/campaigns/${id}/launch`, { method: "POST" }), () => {
      const c = demoCampaigns.get(id);
      if (c) c.status = "active";
      return c as Campaign;
    }),
  pauseCampaign: (id: string) =>
    tryOr(() => req<Campaign>(`/campaigns/${id}/pause`, { method: "POST" }), () => {
      const c = demoCampaigns.get(id);
      if (c) c.status = "paused";
      return c as Campaign;
    }),
  ingestLeads: (id: string, body: { leads: unknown[] } & Record<string, unknown>) =>
    tryOr(
      () => req(`/campaigns/${id}/ingest`, { method: "POST", body: JSON.stringify(body) }),
      { accepted: body.leads.length, duplicates: 0, rejected: 0 },
    ),
  ingestProvider: (id: string, body: { provider: string; max_results: number } & Record<string, unknown>) =>
    tryOr(
      () => req<{ accepted: number; duplicates: number; rejected: number }>(
        `/campaigns/${id}/ingest/provider`, { method: "POST", body: JSON.stringify(body) }),
      { accepted: Math.min(body.max_results, 12), duplicates: 2, rejected: 0 },
    ),
  providers: () =>
    tryOr(() => req<ProviderInfo[]>("/providers"), () => [
      { name: "apollo", display_name: "Apollo.io", homepage: "https://app.apollo.io", implemented: true, configured: false, vault_label: "apollo" },
      { name: "pdl", display_name: "People Data Labs", homepage: "https://www.peopledatalabs.com", implemented: true, configured: false, vault_label: "pdl" },
      { name: "zoominfo", display_name: "ZoomInfo", homepage: "https://www.zoominfo.com", implemented: true, configured: false, vault_label: "zoominfo" },
      { name: "cognism", display_name: "Cognism", homepage: "https://www.cognism.com", implemented: true, configured: false, vault_label: "cognism" },
    ]),

  // pitches / HITL
  pendingPitches: () =>
    tryOr(() => req<Pitch[]>("/pitches/pending"), () =>
      [...demoPitches.values()].filter((p) => p.dispatch_status === "pending_approval")),
  leadPitches: (leadId: string) =>
    tryOr(() => req<Pitch[]>(`/pitches/lead/${leadId}`), () =>
      [...demoPitches.values()].filter((p) => p.lead_id === leadId)),
  editPitch: (id: string, body: Partial<Pitch>) =>
    tryOr(
      () => req<Pitch>(`/pitches/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
      () => mutatePitch(id, (p) => Object.assign(p, body)),
    ),
  approvePitch: (id: string) =>
    tryOr(() => req<Pitch>(`/pitches/${id}/approve`, { method: "POST" }), () =>
      mutatePitch(id, (p) => {
        p.dispatch_status = "scheduled";
        p.scheduled_for = new Date(Date.now() + 5 * 60_000).toISOString();
      })),
  rejectPitch: (id: string) =>
    tryOr(() => req<Pitch>(`/pitches/${id}/reject`, { method: "POST" }), () =>
      mutatePitch(id, (p) => { p.dispatch_status = "cancelled"; })),
  dispatchNow: (id: string) =>
    tryOr(() => req<Pitch>(`/pitches/${id}/dispatch-now`, { method: "POST" }), () =>
      mutatePitch(id, (p) => {
        p.dispatch_status = "sent";
        p.scheduled_for = new Date().toISOString();
      })),

  // settings
  credentials: () => tryOr(() => req<CredentialMeta[]>("/settings/credentials"), () => demoCredentials),
  storeCredential: (body: { kind: string; label: string; secret?: string }) =>
    tryOr(
      () => req<CredentialMeta>("/settings/credentials", { method: "POST", body: JSON.stringify(body) }),
      () => {
        const c: CredentialMeta = {
          id: crypto.randomUUID(), kind: body.kind, label: body.label,
          created_at: new Date().toISOString(), last_rotated_at: null,
        };
        demoCredentials.push(c);
        return c;
      },
    ),
  deleteCredential: (id: string) =>
    tryOr(async () => { await req(`/settings/credentials/${id}`, { method: "DELETE" }); }, () => {
      const i = demoCredentials.findIndex((c) => c.id === id);
      if (i >= 0) demoCredentials.splice(i, 1);
    }),
  webhookEndpoints: () => tryOr(() => req<WebhookEndpointMeta[]>("/webhooks/endpoints"), () => demoEndpoints),
  createWebhookEndpoint: (body: { url: string; provider: string; subscribed_events: string[] }) =>
    tryOr(
      () => req("/webhooks/endpoints", { method: "POST", body: JSON.stringify(body) }),
      () => {
        demoEndpoints.push({
          id: crypto.randomUUID(), url: body.url, provider: body.provider,
          subscribed_events: body.subscribed_events, is_active: true,
        });
      },
    ),
  calendarStatus: () =>
    tryOr(() => req<{
      google_connected: boolean; google_auto_refresh: boolean;
      google_expires_at: string | null; calendly_url: string | null;
    }>("/calendar/status"),
      { google_connected: false, google_auto_refresh: false,
        google_expires_at: null, calendly_url: null }),
  calendarConnect: () => req<{ url: string }>("/calendar/google/connect"),
  calendarDisconnect: () =>
    req("/calendar/disconnect", { method: "POST" }),
  tenantSettings: () =>
    tryOr(() => req<{
      hitl_mode: boolean; postal_address: string; calendly_url: string;
      sending_domain: string; proxy_count: number;
    }>("/settings/tenant"),
      { hitl_mode: true, postal_address: "", calendly_url: "", sending_domain: "", proxy_count: 0 }),
  updateTenant: (body: unknown) =>
    tryOr(() => req("/settings/tenant", { method: "PATCH", body: JSON.stringify(body) }), { ok: true }),
  billingInfo: () => tryOr(() => req<BillingInfo>("/settings/billing"), () => demoBilling),
  checkout: (tier: string) =>
    tryOr(
      () => req<{ checkout_url: string }>(`/settings/billing/checkout?tier=${tier}`, { method: "POST" }),
      () => { demoBilling.plan_tier = tier; return { checkout_url: "" }; },
    ),
  topup: (credits: number) =>
    tryOr(
      () => req<{ checkout_url: string }>(`/settings/billing/topup?credits=${credits}`, { method: "POST" }),
      () => { demoBilling.credit_balance += credits; demoLedger += credits; return { checkout_url: "" }; },
    ),

  // ---- growth surfaces ------------------------------------------------------

  // CSV file upload — multipart, no JSON content-type
  ingestCsv: async (campaignId: string, file: File, attested = false) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("attested", String(attested));
    const res = await fetch(`${BASE}/campaigns/${campaignId}/ingest/csv`, {
      method: "POST",
      headers: token() ? { Authorization: `Bearer ${token()}` } : {},
      body: fd,
    });
    if (!res.ok) throw new Error(await friendlyError(res));
    return res.json() as Promise<{ accepted: number; duplicates: number; rejected: number }>;
  },

  // unified reply inbox
  inbox: (unreadOnly = false) =>
    tryOr(() => req<InboxMessage[]>(`/inbox${unreadOnly ? "?unread=true" : ""}`), []),
  unreadCount: () => tryOr(() => req<{ unread: number }>("/inbox/unread-count"), { unread: 0 }),
  exportInboxCsv: () => downloadFile("/inbox/export.csv", "cognireach-inbox.csv"),
  markRead: (id: string) =>
    tryOr(async () => { await req(`/inbox/${id}/read`, { method: "POST" }); }, undefined),
  draftReply: (id: string) =>
    tryOr(() => req<{ draft: string }>(`/inbox/${id}/draft`, { method: "POST" }), () => {
      throw new Error("unavailable");
    }),
  sendReply: (id: string, body: { body: string; subject?: string }) =>
    req<{ ok: boolean }>(`/inbox/${id}/send`, { method: "POST", body: JSON.stringify(body) }),

  // sending mailboxes
  mailboxes: () => tryOr(() => req<Mailbox[]>("/settings/mailboxes"), []),
  createMailbox: (body: Record<string, unknown>) =>
    req<Mailbox>("/settings/mailboxes", { method: "POST", body: JSON.stringify(body) }),
  updateMailbox: (id: string, body: Record<string, unknown>) =>
    req<Mailbox>(`/settings/mailboxes/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteMailbox: (id: string) =>
    req(`/settings/mailboxes/${id}`, { method: "DELETE" }),
  testMailbox: (id: string) =>
    req<{ ok: boolean; health: string }>(`/settings/mailboxes/${id}/test`, { method: "POST" }),

  // API keys
  apiKeys: () => tryOr(() => req<ApiKey[]>("/settings/api-keys"), []),
  createApiKey: (body: { name: string; scopes: string[] }) =>
    req<ApiKeyCreated>("/settings/api-keys", { method: "POST", body: JSON.stringify(body) }),
  revokeApiKey: (id: string) =>
    req(`/settings/api-keys/${id}`, { method: "DELETE" }),

  // team / RBAC
  teamMembers: () => tryOr(() => req<TeamMember[]>("/team/members"), []),
  teamInvites: () => tryOr(() => req<TeamInvite[]>("/team/invites"), []),
  inviteMember: (body: { email: string; role: string }) =>
    req<TeamInvite>("/team/invite", { method: "POST", body: JSON.stringify(body) }),
  updateMemberRole: (userId: string, role: string) =>
    req<TeamMember>(`/team/${userId}/role`, { method: "PATCH", body: JSON.stringify({ role }) }),
  removeMember: (userId: string) => req(`/team/${userId}`, { method: "DELETE" }),

  // suppression + audit + domain health
  suppressionList: () => tryOr(() => req<SuppressionEntry[]>("/settings/suppression"), []),
  addSuppression: (body: { value: string; reason: string }) =>
    req<SuppressionEntry>("/settings/suppression", { method: "POST", body: JSON.stringify(body) }),
  deleteSuppression: (id: string) => req(`/settings/suppression/${id}`, { method: "DELETE" }),
  auditLog: () => tryOr(() => req<AuditLogEntry[]>("/settings/audit"), []),
  domainCheck: (domain?: string) =>
    req<DomainCheck>(`/settings/domain-check${domain ? `?domain=${encodeURIComponent(domain)}` : ""}`),

  // deliverability
  deliverability: (days = 30) =>
    tryOr(() => req<DeliverabilityReport>(`/analytics/deliverability?days=${days}`), {
      window_days: days, total_sent: 0, delivered: 0, opened: 0, clicked: 0,
      replied: 0, bounced: 0, open_rate: 0, reply_rate: 0, bounce_rate: 0, mailboxes: [],
    }),
  sequenceStats: (campaignId?: string) =>
    tryOr(() => req<SequenceStepStat[]>(
      `/analytics/sequences${campaignId ? `?campaign_id=${campaignId}` : ""}`), []),

  // meetings + revenue
  meetings: (status?: string) =>
    tryOr(() => req<Meeting[]>(`/meetings${status ? `?status=${status}` : ""}`), []),
  markMeeting: (id: string, action: "attended" | "no-show" | "closed") =>
    req<Meeting>(`/meetings/${id}/${action}`, { method: "POST" }),
  revenue: () =>
    tryOr(() => req<RevenueOut>("/analytics/revenue"),
          { total_cents: 0, payments: 0, by_kind: {}, last_30d_cents: 0 }),
  sendInvoice: (amountUsd: number, description: string) =>
    req<{ invoice_id: string; hosted_url: string | null }>(
      "/settings/billing/invoice",
      { method: "POST", body: JSON.stringify({ amount_usd: amountUsd, description }) }),

  // prospect scout
  discoverProspects: (body: DiscoveryRunIn) =>
    req<DiscoveryRun>("/prospects/discover", { method: "POST", body: JSON.stringify(body) }),
  prospectRuns: () => tryOr(() => req<DiscoveryRun[]>("/prospects/runs"), []),
  prospects: (params?: { status?: string; min_score?: number; q?: string; run_id?: string }) => {
    const sp = new URLSearchParams();
    if (params?.status) sp.set("status", params.status);
    if (params?.min_score) sp.set("min_score", String(params.min_score));
    if (params?.q) sp.set("q", params.q);
    if (params?.run_id) sp.set("run_id", params.run_id);
    const qs = sp.toString();
    return tryOr(() => req<Prospect[]>(`/prospects${qs ? `?${qs}` : ""}`), []);
  },
  analyzeUrl: (url: string, extra_context: string) =>
    req<{
      reachable: boolean; needs_manual: boolean; reason: string;
      product_summary: string | null; offer_context: string | null;
      roles: string[]; industries: string[]; geographies: string[];
      keywords: string[]; need_terms: string[];
    }>("/prospects/analyze-url", { method: "POST", body: JSON.stringify({ url, extra_context }) }),
  prospectSources: () =>
    tryOr(() => req<{ providers: string[]; apify: boolean; licensed: boolean; any: boolean }>("/prospects/sources"),
          { providers: [], apify: false, licensed: false, any: false }),
  prospectStats: () =>
    tryOr(() => req<ProspectStats>("/prospects/stats"),
          { total: 0, discovered: 0, shortlisted: 0, invite_drafted: 0, invited: 0,
            declined: 0, avg_need_score: 0, avg_fit_score: 0, runs: 0 }),
  shortlistProspects: (ids: string[]) =>
    req<{ shortlisted: number }>("/prospects/shortlist",
      { method: "POST", body: JSON.stringify({ prospect_ids: ids }) }),
  declineProspects: (ids: string[]) =>
    req<{ declined: number }>("/prospects/decline",
      { method: "POST", body: JSON.stringify({ prospect_ids: ids }) }),
  draftInvites: (ids: string[]) =>
    req<{ queued: number }>("/prospects/draft-invites",
      { method: "POST", body: JSON.stringify({ prospect_ids: ids }) }),
  sendInvites: (ids: string[]) =>
    req<{ promoted: number; skipped: string[]; note: string }>("/prospects/send-invites",
      { method: "POST", body: JSON.stringify({ prospect_ids: ids }) }),
  prospect: (id: string) => tryOr(() => req<Prospect>(`/prospects/${id}`), null),
  updateProspect: (id: string, body: { invite_subject?: string; invite_body?: string; first_name?: string | null; last_name?: string | null; title?: string | null; corporate_email?: string | null; linkedin_url?: string | null; phone?: string | null }) =>
    req<Prospect>(`/prospects/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  findProspectContact: (id: string) =>
    req<Prospect>(`/prospects/${id}/find-contact`, { method: "POST" }),
  redraftInvite: (id: string) =>
    req<{ queued: number }>(`/prospects/${id}/redraft`, { method: "POST" }),
  deleteProspect: (id: string) =>
    req(`/prospects/${id}`, { method: "DELETE" }),

  // marketplace + growth engine
  createListing: (body: {
    listing_type: "sell" | "buy"; title: string; description: string;
    category?: string | null; pricing_model?: string | null;
    target_icp?: string | null; company_name?: string | null;
    company_domain?: string | null;
  }) =>
    req<MarketplaceListing>("/marketplace/listings", { method: "POST", body: JSON.stringify(body) }),
  listings: (params?: { type?: string; category?: string; status?: string; mine?: boolean; q?: string; page?: number }) => {
    const qs = new URLSearchParams();
    if (params?.type) qs.set("type", params.type);
    if (params?.category) qs.set("category", params.category);
    if (params?.status) qs.set("status", params.status);
    if (params?.mine) qs.set("mine", "true");
    if (params?.q) qs.set("q", params.q);
    if (params?.page) qs.set("page", String(params.page));
    const s = qs.toString();
    return tryOr(() => req<ListingPage>(`/marketplace/listings${s ? `?${s}` : ""}`),
      { items: [], total: 0, page: 1, per_page: 20 });
  },
  listingMatches: (id: string) =>
    req<{ listing: MarketplaceListing; matches: MarketplaceListing[] }>(
      `/marketplace/matches/${id}`),
  updateListing: (id: string, body: { title?: string; description?: string; category?: string; pricing_model?: string; target_icp?: string; status?: string }) =>
    req<MarketplaceListing>(`/marketplace/listings/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  inquireListing: (listing_id: string, message?: string) =>
    req<MarketplaceDeal>("/marketplace/inquire", { method: "POST", body: JSON.stringify({ listing_id, message }) }),
  deals: () =>
    tryOr(() => req<{ items: MarketplaceDeal[]; total: number }>("/marketplace/deals"), { items: [], total: 0 }),
  growthProfile: () =>
    tryOr(() => req<{ business_description: string }>("/growth/profile"), { business_description: "" }),
  analyzeGrowth: (business_description: string) =>
    req<{ status: string; recommendations?: GrowthRecommendation[] }>("/growth/analyze",
      { method: "POST", body: JSON.stringify({ business_description }) }),
  recommendations: (status?: string) =>
    tryOr(() => req<{ items: GrowthRecommendation[]; total: number }>(
      `/growth/recommendations${status ? `?status=${status}` : ""}`),
      { items: [], total: 0 }),
  updateRecommendation: (id: string, status: string) =>
    req<GrowthRecommendation>(`/growth/recommendations/${id}`,
      { method: "PATCH", body: JSON.stringify({ status }) }),
  enrichCompany: (domain: string) =>
    req<CompanyIntel>("/growth/enrich", { method: "POST", body: JSON.stringify({ domain }) }),
  companies: (params?: { domain?: string; industry?: string; page?: number }) => {
    const qs = new URLSearchParams();
    if (params?.domain) qs.set("domain", params.domain);
    if (params?.industry) qs.set("industry", params.industry);
    if (params?.page) qs.set("page", String(params.page));
    const s = qs.toString();
    return tryOr(() => req<{ items: CompanyIntel[]; total: number }>(
      `/growth/companies${s ? `?${s}` : ""}`), { items: [], total: 0 });
  },

  // intent orchestrator
  submitIntent: (raw_prompt: string) =>
    req<IntentPrompt>("/intent/submit", { method: "POST", body: JSON.stringify({ raw_prompt }) }),
  intentMatches: (promptId: string) =>
    tryOr(() => req<IntentMatch[]>(`/intent/${promptId}/matches`), []),
  intentPrompts: () =>
    tryOr(() => req<{ items: IntentPrompt[]; total: number }>("/intent/prompts"),
      { items: [], total: 0 }),

  // universal engine
  universalExecute: (body: { prompt: string; project_url?: string; calendar_token?: string }) =>
    req<{ task_id: string; status: string }>("/universal/execute",
      { method: "POST", body: JSON.stringify(body) }),
  universalMatches: (taskId: string) =>
    tryOr(() => req<TargetMatch[]>(`/universal/${taskId}/matches`), []),
  universalStatus: (taskId: string) =>
    tryOr(() => req<IntentPrompt>(`/universal/${taskId}/status`), null),
  universalSend: (matchId: string) =>
    req<TargetMatch>(`/universal/matches/${matchId}/send`, { method: "POST" }),
  universalHunt: (matchId: string) =>
    req<TargetMatch>(`/universal/matches/${matchId}/hunt`, { method: "POST" }),
  universalBook: (matchId: string) =>
    req<BookedMeeting>(`/universal/matches/${matchId}/book`, { method: "POST" }),
  universalPipeline: () =>
    tryOr(() => req<UniversalPipeline>("/universal/pipeline/summary"),
      { targets: 0, by_status: {}, meetings_booked: 0 }),
  universalMeetings: () =>
    tryOr(() => req<BookedMeeting[]>("/universal/meetings/list"), []),
};

/** SSE stream for the agent reasoning terminal. EventSource can't send
 * Authorization headers, so the JWT rides as a query param. */
export function streamAgentLogs(onEvent: (log: AgentLog) => void): () => void {
  const t = token();
  const url = `${BASE}/analytics/agent-logs/stream${t ? `?token=${encodeURIComponent(t)}` : ""}`;
  const es = new EventSource(url);
  es.onmessage = (e) => {
    try {
      onEvent(JSON.parse(e.data) as AgentLog);
    } catch {
      /* malformed event */
    }
  };
  return () => es.close();
}
