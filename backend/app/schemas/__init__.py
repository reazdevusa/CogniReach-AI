"""Pydantic request/response contracts for the REST API."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field


# ---- auth ----

class RegisterRequest(BaseModel):
    company_name: str
    email: EmailStr
    password: str = Field(min_length=10)
    full_name: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    tenant_id: uuid.UUID
    plan_tier: str
    credit_balance: int
    hitl_mode: bool


class MeResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    tenant_id: uuid.UUID
    company_name: str
    plan_tier: str
    credit_balance: int
    hitl_mode: bool
    email_verified: bool = False


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    password: str = Field(min_length=10)


# ---- campaigns / ICP ----

class ICPFilter(BaseModel):
    roles: list[str] = []
    seniority: list[str] = []
    geographies: list[str] = []
    industries: list[str] = []
    company_size_min: int | None = None
    company_size_max: int | None = None
    tech_stack: list[str] = []
    keywords: list[str] = []


class SequenceStep(BaseModel):
    channel: Literal["linkedin_connect", "linkedin_message", "linkedin_inmail", "cold_email"]
    delay_days: int = 0
    fallback: bool = False


class CampaignCreate(BaseModel):
    name: str
    target_icp: ICPFilter = ICPFilter()
    linkedin_daily_cap: int = Field(default=18, le=20)
    email_daily_cap: int = Field(default=50, le=200)
    schedule_window: dict[str, Any] = {}
    sequence: list[SequenceStep] = [SequenceStep(channel="linkedin_connect"),
                                  SequenceStep(channel="cold_email", delay_days=3, fallback=True)]


class CampaignOut(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    target_icp_json: dict
    linkedin_daily_cap: int
    email_daily_cap: int
    created_at: datetime
    lead_count: int = 0

    model_config = {"from_attributes": True}


# ---- leads ----

class LeadIngestItem(BaseModel):
    linkedin_url: str | None = None
    corporate_email: EmailStr | None = None
    first_name: str | None = None
    last_name: str | None = None
    title: str | None = None
    company_name: str | None = None
    company_domain: str | None = None
    country: str | None = None
    timezone: str | None = None


class LeadIngestRequest(BaseModel):
    leads: list[LeadIngestItem]
    source: Literal["csv", "json", "linkedin_search", "webhook"] = "json"
    linkedin_search_url: str | None = None
    dedup_providers: list[str] | None = None  # e.g. ["hubspot"] → skip CRM-known contacts
    # uploader affirms lawful basis for this data — recorded in the audit log
    data_rights_attested: bool = False


class LeadIngestResult(BaseModel):
    accepted: int
    duplicates: int
    rejected: int


class ProviderSearchRequest(BaseModel):
    provider: Literal["apollo", "pdl", "zoominfo", "cognism"]
    use_campaign_icp: bool = True
    roles: list[str] = []
    seniority: list[str] = []
    geographies: list[str] = []
    industries: list[str] = []
    company_size_min: int | None = None
    company_size_max: int | None = None
    keywords: list[str] = []
    max_results: int = Field(default=25, ge=1, le=100)


class ProviderInfo(BaseModel):
    name: str
    display_name: str
    homepage: str
    implemented: bool
    configured: bool
    vault_label: str


class LeadOut(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    linkedin_url: str | None
    corporate_email: str | None
    first_name: str | None
    last_name: str | None
    title: str | None
    company_name: str | None
    company_domain: str | None
    status: str
    priority_score: int
    created_at: datetime

    model_config = {"from_attributes": True}


class LeadIntelligenceOut(BaseModel):
    tech_stack: list[str]
    news_signals: list[dict]
    identified_gaps: list[dict]
    intent_signals: list[dict] = []
    scraped_at: datetime | None

    model_config = {"from_attributes": True}


class LeadDetail(LeadOut):
    intelligence: LeadIntelligenceOut | None = None


# ---- pitches / HITL ----

class PitchOut(BaseModel):
    id: uuid.UUID
    lead_id: uuid.UUID
    step: int
    channel: str
    subject: str | None
    icebreaker_text: str
    gap_observation_text: str
    cta_text: str
    full_body_text: str
    dispatch_status: str
    scheduled_for: datetime | None
    created_at: datetime
    lead_name: str | None = None
    company_name: str | None = None

    model_config = {"from_attributes": True}


class PitchEdit(BaseModel):
    subject: str | None = None
    icebreaker_text: str | None = None
    gap_observation_text: str | None = None
    cta_text: str | None = None
    full_body_text: str | None = None


# ---- meetings & revenue ----

class MeetingOut(BaseModel):
    id: uuid.UUID
    lead_id: uuid.UUID
    provider: str
    invitee_email: str | None
    scheduled_start: datetime | None
    scheduled_end: datetime | None
    meeting_url: str | None
    status: str
    created_at: datetime
    lead_name: str | None = None
    company_name: str | None = None
    lead_status: str | None = None

    model_config = {"from_attributes": True}


class InvoiceRequest(BaseModel):
    """High-ticket one-off invoice — retainer / performance fee."""
    amount_usd: float = Field(gt=0, le=1_000_000)
    description: str = "CogniReach retainer / performance fee"
    days_until_due: int = Field(default=7, ge=1, le=90)


class InvoiceOut(BaseModel):
    invoice_id: str
    hosted_url: str | None
    amount_cents: int
    status: str


class RevenueOut(BaseModel):
    total_cents: int
    payments: int
    by_kind: dict[str, int]
    last_30d_cents: int


# ---- analytics ----

class MetricsSummary(BaseModel):
    leads_processed: int
    pitches_sent: int
    open_rate: float
    reply_rate: float
    positive_replies: int
    booked_calls: int
    credits_remaining: int


class FunnelStage(BaseModel):
    stage: str
    count: int


class AgentLogOut(BaseModel):
    id: uuid.UUID
    agent: str
    level: str
    message: str
    meta: dict
    created_at: datetime

    model_config = {"from_attributes": True}


# ---- settings / vault ----

class CredentialCreate(BaseModel):
    kind: Literal["linkedin_session", "smtp", "api_key", "proxy", "webhook_secret"]
    label: str
    secret: str


class CredentialMeta(BaseModel):
    id: uuid.UUID
    kind: str
    label: str
    created_at: datetime
    last_rotated_at: datetime | None

    model_config = {"from_attributes": True}


class WebhookEndpointCreate(BaseModel):
    url: str
    provider: Literal["slack", "hubspot", "zapier", "calendly", "custom"]
    subscribed_events: list[str] = []


class TenantSettingsUpdate(BaseModel):
    hitl_mode: bool | None = None
    linkedin_search_url: str | None = None
    proxy_list: list[str] | None = None
    sending_domain: str | None = None        # e.g. acme.com — from-address domain
    tracking_domain: str | None = None       # e.g. track.acme.com — link tracking
    dkim_selector: str | None = None         # for the DNS health check
    verify_before_send: bool | None = None   # hard-verify emails at dispatch
    crm_dedup: bool | None = None            # check CRM for existing contacts at ingest
    business_hours: dict[str, Any] | None = None  # {timezone, start_hour, end_hour, weekdays}
    postal_address: str | None = None        # CAN-SPAM physical address in email footers
    calendly_url: str | None = None          # booking link used as pitch CTA + webhook attribution
    calendar_token: str | None = None        # Google Calendar OAuth access token (auto-booking)


class BillingInfo(BaseModel):
    tax_note: str = (
        "Prices are USD and exclusive of tax. Stripe Tax (VAT/GST/sales tax) "
        "is enabled on checkout when STRIPE_TAX_ENABLED=true."
    )
    plan_tier: str
    credit_balance: int
    stripe_customer_id: str | None
    usage_30d: int


# ---- team / RBAC ----

class MemberOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class InviteCreate(BaseModel):
    email: EmailStr
    role: Literal["admin", "member", "viewer"] = "member"


class InviteOut(BaseModel):
    id: uuid.UUID
    email: str
    role: str
    expires_at: datetime

    model_config = {"from_attributes": True}


class AcceptInviteRequest(BaseModel):
    token: str
    full_name: str
    password: str = Field(min_length=10)


class RoleUpdate(BaseModel):
    role: Literal["admin", "member", "viewer"]


# ---- sending mailboxes ----

class MailboxCreate(BaseModel):
    label: str
    email_address: EmailStr
    from_name: str = ""
    provider: Literal["smtp", "resend", "google", "microsoft"] = "smtp"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None   # stored in vault, never returned
    daily_cap: int = Field(default=30, le=500)


class MailboxOut(BaseModel):
    id: uuid.UUID
    label: str
    email_address: str
    from_name: str
    provider: str
    daily_cap: int
    sends_today: int
    is_active: bool
    health: str
    last_error: str | None

    model_config = {"from_attributes": True}


class MailboxUpdate(BaseModel):
    label: str | None = None
    daily_cap: int | None = Field(default=None, le=500)
    is_active: bool | None = None


# ---- API keys ----

class ApiKeyCreate(BaseModel):
    name: str
    scopes: list[str] = ["leads:read", "leads:write", "campaigns:read", "stats:read"]


class ApiKeyOut(BaseModel):
    id: uuid.UUID
    name: str
    prefix: str
    scopes: list[str]
    last_used_at: datetime | None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class ApiKeyCreated(ApiKeyOut):
    key: str  # returned ONCE — store it


# ---- unified inbox ----

class InboxMessageOut(BaseModel):
    id: uuid.UUID
    lead_id: uuid.UUID | None
    lead_name: str | None = None
    company_name: str | None = None
    direction: str
    channel: str
    from_addr: str | None
    subject: str | None
    body: str
    sentiment_label: str | None
    is_read: bool
    ai_draft: str | None
    created_at: datetime


class InboxSendBody(BaseModel):
    body: str
    subject: str | None = None


# ---- suppression ----

class SuppressionCreate(BaseModel):
    value: str   # email or domain
    reason: str = "manual"


class SuppressionOut(BaseModel):
    id: uuid.UUID
    value: str
    kind: str
    reason: str
    source: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ---- audit ----

class AuditLogOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    action: str
    target_type: str | None
    target_id: str | None
    meta: dict
    created_at: datetime

    model_config = {"from_attributes": True}


# ---- dns / domain health ----

class DomainCheckOut(BaseModel):
    domain: str
    mx: bool
    spf: bool
    dkim: bool
    dmarc: bool
    healthy: bool
    notes: list[str]


# ---- deliverability ----

class MailboxStats(BaseModel):
    mailbox_id: uuid.UUID | None
    label: str
    email_address: str | None
    sent: int
    delivered: int
    bounced: int
    replied: int
    bounce_rate: float
    reply_rate: float


class DeliverabilityReport(BaseModel):
    window_days: int
    total_sent: int
    delivered: int
    opened: int
    clicked: int
    replied: int
    bounced: int
    open_rate: float
    reply_rate: float
    bounce_rate: float
    mailboxes: list[MailboxStats]


class SequenceStepStat(BaseModel):
    step: int
    channel: str
    variant: str
    sent: int
    opened: int
    replied: int
    reply_rate: float


# ---- inbound webhooks ----

class InboundReply(BaseModel):
    lead_email: str | None = None
    linkedin_url: str | None = None
    external_message_id: str | None = None
    text: str
    subject: str | None = None
    source: Literal["email", "linkedin", "imap", "unipile", "manual"] = "email"


# ---- prospect scout ----

class DiscoveryRunIn(BaseModel):
    """Kick off a Prospect Scout sweep. Mirrors ProviderQuery + offer context."""
    name: str = "Prospect discovery"
    roles: list[str] = Field(default_factory=lambda: ["Founder", "CEO", "VP Sales", "Head of Sales"])
    seniority: list[str] = Field(default_factory=list)
    geographies: list[str] = Field(default_factory=list)
    industries: list[str] = Field(default_factory=list)
    company_size_min: int | None = None
    company_size_max: int | None = None
    keywords: list[str] = Field(default_factory=list)
    need_terms: list[str] = Field(default_factory=list)   # extra pain terms to scan for
    offer_context: str = ""                                # what you're offering — drives the invite letter
    provider: str | None = None                            # auto-pick a configured one when unset
    seed_domains: list[str] = Field(default_factory=list)  # pasted target websites — free source, no keys needed
    max_results: int = Field(default=25, ge=1, le=200)


class DiscoveryRunOut(BaseModel):
    id: uuid.UUID
    name: str
    query_json: dict
    provider: str | None
    status: str
    found: int
    scored: int
    shortlisted: int
    error: str | None
    created_at: datetime
    completed_at: datetime | None

    model_config = {"from_attributes": True}


class NeedSignalOut(BaseModel):
    type: str
    label: str
    detail: str
    evidence: str = ""


class ProspectOut(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    first_name: str | None
    last_name: str | None
    corporate_email: str | None
    linkedin_url: str | None
    phone: str | None = None
    title: str | None
    company_name: str | None
    company_domain: str | None
    need_score: int
    fit_score: int
    need_signals: list[dict]
    need_reasoning: str | None
    source: str
    status: str
    invite_subject: str | None
    invite_body: str | None
    lead_id: uuid.UUID | None
    lead_status: str | None = None
    invited_at: datetime | None
    contact_hunted_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ProspectPatch(BaseModel):
    invite_subject: str | None = None
    invite_body: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    title: str | None = None
    corporate_email: str | None = None  # "" clears the stored value
    linkedin_url: str | None = None
    phone: str | None = None            # "" clears the stored value


class ProspectIdsIn(BaseModel):
    prospect_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class ProspectStats(BaseModel):
    total: int
    discovered: int
    shortlisted: int
    invite_drafted: int
    invited: int
    declined: int
    avg_need_score: int
    avg_fit_score: int
    runs: int


class UrlAnalyzeIn(BaseModel):
    url: str = Field(min_length=4, max_length=2000)
    extra_context: str = ""   # user-pasted details for private/gated apps


class UrlAnalyzeOut(BaseModel):
    reachable: bool
    needs_manual: bool = False
    reason: str = ""
    product_summary: str | None = None
    offer_context: str | None = None
    roles: list[str] = []
    industries: list[str] = []
    geographies: list[str] = []
    keywords: list[str] = []
    need_terms: list[str] = []


# ============================================================ marketplace


class ListingIn(BaseModel):
    listing_type: str = Field(pattern="^(sell|buy)$")
    title: str = Field(min_length=3, max_length=255)
    description: str = Field(min_length=10, max_length=8000)
    category: str | None = Field(default=None, max_length=120)
    pricing_model: str | None = Field(default=None, max_length=120)
    target_icp: str | None = Field(default=None, max_length=2000)
    company_name: str | None = Field(default=None, max_length=255)
    company_domain: str | None = Field(default=None, max_length=255)


class ListingOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    tenant_id: uuid.UUID
    listing_type: str
    title: str
    category: str | None = None
    description: str
    pricing_model: str | None = None
    target_icp: str | None = None
    status: str
    company_name: str | None = None
    company_domain: str | None = None
    created_at: datetime
    score: float | None = None      # filled by semantic search/matches


class ListingPatch(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=255)
    description: str | None = Field(default=None, min_length=10, max_length=8000)
    category: str | None = None
    pricing_model: str | None = None
    target_icp: str | None = None
    status: str | None = Field(default=None, pattern="^(active|paused|closed)$")


class InquireIn(BaseModel):
    listing_id: uuid.UUID
    message: str | None = Field(default=None, max_length=4000)


class DealOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    listing_id: uuid.UUID
    buyer_tenant_id: uuid.UUID
    seller_tenant_id: uuid.UUID
    status: str
    message: str | None = None
    created_at: datetime


class ListingPage(BaseModel):
    items: list[ListingOut]
    total: int
    page: int
    per_page: int


# ------------------------------------------------------- growth engine


class GrowthAnalyzeIn(BaseModel):
    business_description: str = Field(min_length=20, max_length=8000)


class RecommendationOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    match_score: float
    match_reason: str | None = None
    recommended_action: str | None = None
    suggested_pitch: str | None = None
    target_name: str | None = None
    target_domain: str | None = None
    listing_id: uuid.UUID | None = None
    status: str
    created_at: datetime


class RecommendationPatch(BaseModel):
    status: str = Field(pattern="^(new|saved|dismissed|connected)$")


class RecommendationPage(BaseModel):
    items: list[RecommendationOut]
    total: int


class EnrichIn(BaseModel):
    domain: str = Field(min_length=3, max_length=255)
    force: bool = False


class CompanyIntelOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    domain: str
    company_name: str | None = None
    industry: str | None = None
    employee_count: int | None = None
    tech_stack: list = []
    business_summary: str | None = None
    last_enriched_at: datetime | None = None


# ------------------------------------------------- intent orchestrator


class IntentSubmitIn(BaseModel):
    raw_prompt: str = Field(min_length=4, max_length=4000)


class IntentPromptOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    raw_prompt: str
    classified_intent: str | None = None
    extracted_parameters: dict = {}
    status: str
    progress_events: list = []
    created_at: datetime


class IntentMatchOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    matched_entity_type: str
    matched_entity_data: dict
    match_score: float
    match_reasoning: str | None = None
    recommended_action: str | None = None
    created_at: datetime


# ------------------------------------------------- universal engine


class UniversalExecuteIn(BaseModel):
    prompt: str = Field(min_length=4, max_length=4000)
    project_url: str | None = Field(default=None, max_length=2000)
    source_app_id: str | None = Field(default=None, max_length=100)
    calendar_token: str | None = None   # Google Calendar OAuth access token


class TargetMatchOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    entity_type: str
    entity_name: str | None = None
    entity_email: str | None = None
    entity_domain: str | None = None
    entity_data: dict = {}
    match_score: float
    reasoning: str | None = None
    pitch_text: str | None = None
    outreach_status: str
    sent_at: datetime | None = None
    created_at: datetime


class BookedMeetingOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    target_match_id: uuid.UUID | None = None
    prospect_email: str | None = None
    meeting_time: datetime | None = None
    calendar_event_id: str | None = None
    meeting_url: str | None = None
    provider: str
    meeting_status: str
    created_at: datetime


class ExternalProjectOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    source_app_id: str | None = None
    project_name: str | None = None
    project_url: str | None = None
    raw_description: str | None = None
    extracted_icp: dict = {}
    created_at: datetime
