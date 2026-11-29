/** API contracts — mirror backend/app/schemas. */

export type LeadStatus =
  | "new" | "scraping" | "enriched" | "analyzed" | "pitch_ready"
  | "awaiting_approval" | "queued" | "contacted" | "replied" | "paused"
  | "unsubscribed" | "bounced" | "converted"
  | "meeting_booked" | "meeting_attended" | "deal_closed" | "no_show";

export interface Lead {
  id: string;
  campaign_id: string;
  linkedin_url: string | null;
  corporate_email: string | null;
  first_name: string | null;
  last_name: string | null;
  title: string | null;
  company_name: string | null;
  company_domain: string | null;
  status: LeadStatus;
  priority_score: number;
  created_at: string;
}

export interface GapFinding {
  gap_type: string;
  title: string;
  description: string;
  quantified_impact: string;
  confidence: number;
  verified: boolean;
  evidence: { claim: string; source_excerpt: string }[];
}

export interface NewsSignal {
  headline: string;
  url: string;
  published_at: string | null;
  category: string;
  snippet: string;
}

export interface LeadIntelligence {
  tech_stack: string[];
  news_signals: NewsSignal[];
  identified_gaps: GapFinding[];
  scraped_at: string | null;
}

export interface LeadDetail extends Lead {
  intelligence: LeadIntelligence | null;
}

export interface Pitch {
  id: string;
  lead_id: string;
  step: number;
  channel: string;
  subject: string | null;
  icebreaker_text: string;
  gap_observation_text: string;
  cta_text: string;
  full_body_text: string;
  dispatch_status: string;
  scheduled_for: string | null;
  created_at: string;
  lead_name?: string | null;
  company_name?: string | null;
}

export interface Campaign {
  id: string;
  name: string;
  status: string;
  target_icp_json: Record<string, unknown>;
  linkedin_daily_cap: number;
  email_daily_cap: number;
  created_at: string;
  lead_count: number;
}

export interface MetricsSummary {
  leads_processed: number;
  pitches_sent: number;
  open_rate: number;
  reply_rate: number;
  positive_replies: number;
  booked_calls: number;
  credits_remaining: number;
}

export interface FunnelStage {
  stage: string;
  count: number;
}

export interface AgentLog {
  id: string;
  agent: string;
  level: "info" | "warn" | "error" | "success";
  message: string;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface CredentialMeta {
  id: string;
  kind: string;
  label: string;
  created_at: string;
  last_rotated_at: string | null;
}

export interface BillingInfo {
  plan_tier: string;
  credit_balance: number;
  stripe_customer_id: string | null;
  usage_30d: number;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  tenant_id: string;
  plan_tier: string;
  credit_balance: number;
  hitl_mode: boolean;
}

export interface MeResponse {
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  tenant_id: string;
  company_name: string;
  plan_tier: string;
  credit_balance: number;
  hitl_mode: boolean;
  email_verified: boolean;
}

export interface ChecklistStep {
  key: string;
  title: string;
  hint: string;
  href: string;
  done: boolean;
}

export interface OnboardingChecklist {
  steps: ChecklistStep[];
  done_count: number;
  total: number;
  dismissed: boolean;
}

export interface ProviderInfo {
  name: string;
  display_name: string;
  homepage: string;
  implemented: boolean;
  configured: boolean;
  vault_label: string;
}

export interface WebhookEndpointMeta {
  id: string;
  url: string;
  provider: string;
  subscribed_events: string[];
  is_active: boolean;
}

// ---------------------------------------------------------------------------
// growth surfaces

export interface InboxMessage {
  id: string;
  lead_id: string | null;
  lead_name: string | null;
  company_name: string | null;
  direction: "inbound" | "outbound";
  channel: string;
  from_addr: string | null;
  subject: string | null;
  body: string;
  sentiment_label: string | null;
  is_read: boolean;
  ai_draft: string | null;
  created_at: string;
}

export interface Mailbox {
  id: string;
  label: string;
  email_address: string;
  from_name: string;
  provider: string;
  daily_cap: number;
  sends_today: number;
  is_active: boolean;
  health: "good" | "warming" | "degraded";
  last_error: string | null;
}

export interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  last_used_at: string | null;
  is_active: boolean;
  created_at: string;
}

export interface ApiKeyCreated extends ApiKey {
  key: string; // returned once at creation
}

export interface TeamMember {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
}

export interface TeamInvite {
  id: string;
  email: string;
  role: string;
  expires_at: string;
}

export interface SuppressionEntry {
  id: string;
  value: string;
  kind: "email" | "domain";
  reason: string;
  source: string | null;
  created_at: string;
}

export interface AuditLogEntry {
  id: string;
  user_id: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface DomainCheck {
  domain: string;
  mx: boolean;
  spf: boolean;
  dkim: boolean;
  dmarc: boolean;
  healthy: boolean;
  notes: string[];
}

export interface MailboxStats {
  mailbox_id: string | null;
  label: string;
  email_address: string | null;
  sent: number;
  delivered: number;
  bounced: number;
  replied: number;
  bounce_rate: number;
  reply_rate: number;
}

export interface DeliverabilityReport {
  window_days: number;
  total_sent: number;
  delivered: number;
  opened: number;
  clicked: number;
  replied: number;
  bounced: number;
  open_rate: number;
  reply_rate: number;
  bounce_rate: number;
  mailboxes: MailboxStats[];
}

export interface SequenceStepStat {
  step: number;
  channel: string;
  variant: string;
  sent: number;
  opened: number;
  replied: number;
  reply_rate: number;
}

export interface Meeting {
  id: string;
  lead_id: string;
  provider: string;
  invitee_email: string | null;
  scheduled_start: string | null;
  scheduled_end: string | null;
  meeting_url: string | null;
  status: string;
  created_at: string;
  lead_name: string | null;
  company_name: string | null;
  lead_status: string | null;
}

export interface RevenueOut {
  total_cents: number;
  payments: number;
  by_kind: Record<string, number>;
  last_30d_cents: number;
}

export interface DiscoveryRun {
  id: string;
  name: string;
  query_json: Record<string, unknown>;
  provider: string | null;
  status: "queued" | "running" | "done" | "failed" | string;
  found: number;
  scored: number;
  shortlisted: number;
  error: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface NeedSignal {
  type: string;
  label: string;
  detail: string;
  evidence: string;
  top?: boolean;
  weight?: number;
}

export interface Prospect {
  id: string;
  run_id: string;
  first_name: string | null;
  last_name: string | null;
  corporate_email: string | null;
  linkedin_url: string | null;
  phone: string | null;
  title: string | null;
  company_name: string | null;
  company_domain: string | null;
  need_score: number;
  fit_score: number;
  need_signals: NeedSignal[];
  need_reasoning: string | null;
  source: string;
  status: "discovered" | "shortlisted" | "invite_drafted" | "invited" | "declined" | string;
  invite_subject: string | null;
  invite_body: string | null;
  lead_id: string | null;
  lead_status: string | null;
  invited_at: string | null;
  contact_hunted_at: string | null;
  created_at: string;
}

export interface ProspectStats {
  total: number;
  discovered: number;
  shortlisted: number;
  invite_drafted: number;
  invited: number;
  declined: number;
  avg_need_score: number;
  avg_fit_score: number;
  runs: number;
}

export interface DiscoveryRunIn {
  name?: string;
  roles?: string[];
  seniority?: string[];
  geographies?: string[];
  industries?: string[];
  company_size_min?: number | null;
  company_size_max?: number | null;
  keywords?: string[];
  need_terms?: string[];
  offer_context?: string;
  provider?: string | null;
  seed_domains?: string[];
  max_results?: number;
}

// ---------------------------------------------------------- marketplace

export interface MarketplaceListing {
  id: string;
  tenant_id: string;
  listing_type: "sell" | "buy";
  title: string;
  category: string | null;
  description: string;
  pricing_model: string | null;
  target_icp: string | null;
  status: "active" | "paused" | "closed";
  company_name: string | null;
  company_domain: string | null;
  created_at: string;
  score: number | null;
}

export interface ListingPage {
  items: MarketplaceListing[];
  total: number;
  page: number;
  per_page: number;
}

export interface MarketplaceDeal {
  id: string;
  listing_id: string;
  buyer_tenant_id: string;
  seller_tenant_id: string;
  status: "inquiry" | "negotiating" | "closed_won" | "closed_lost";
  message: string | null;
  created_at: string;
}

export interface GrowthRecommendation {
  id: string;
  match_score: number;
  match_reason: string | null;
  recommended_action: string | null;
  suggested_pitch: string | null;
  target_name: string | null;
  target_domain: string | null;
  listing_id: string | null;
  status: "new" | "saved" | "dismissed" | "connected";
  created_at: string;
}

export interface CompanyIntel {
  id: string;
  domain: string;
  company_name: string | null;
  industry: string | null;
  employee_count: number | null;
  tech_stack: string[];
  business_summary: string | null;
  last_enriched_at: string | null;
}

// ------------------------------------------------- intent orchestrator

export interface IntentPrompt {
  id: string;
  raw_prompt: string;
  classified_intent: string | null;
  extracted_parameters: Record<string, unknown>;
  status: "processing" | "completed" | "failed";
  progress_events: { step: string; detail: string; ts: string }[];
  created_at: string;
}

export interface IntentMatch {
  id: string;
  matched_entity_type: string;
  matched_entity_data: {
    id?: string; name?: string; domain?: string; summary?: string;
    [k: string]: unknown;
  };
  match_score: number;
  match_reasoning: string | null;
  recommended_action: string | null;
  created_at: string;
}

// ------------------------------------------------- universal engine

export interface TargetMatch {
  id: string;
  entity_type: string;
  entity_name: string | null;
  entity_email: string | null;
  entity_domain: string | null;
  entity_data: Record<string, unknown>;
  match_score: number;
  reasoning: string | null;
  pitch_text: string | null;
  outreach_status: "pending" | "sent" | "replied" | "booked" | "failed" | "suppressed";
  sent_at: string | null;
  created_at: string;
}

export interface BookedMeeting {
  id: string;
  target_match_id: string | null;
  prospect_email: string | null;
  meeting_time: string | null;
  calendar_event_id: string | null;
  meeting_url: string | null;
  provider: string;
  meeting_status: string;
  created_at: string;
}

export interface UniversalPipeline {
  targets: number;
  by_status: Record<string, number>;
  meetings_booked: number;
}
