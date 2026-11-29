"""SQLAlchemy 2.0 models — multi-tenant schema.

Tenancy strategy: every business table carries `tenant_id` (FK -> tenants.id,
indexed). Queries are tenant-scoped at the repository layer AND enforced by
Postgres Row-Level-Security policies installed in alembic migration 0001.
"""
from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


def _now() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


# ---------------------------------------------------------------- enums


class PlanTier(str, enum.Enum):
    STARTER = "starter"      # $199/mo
    PRO = "pro"              # $499/mo
    ENTERPRISE = "enterprise"  # $999/mo


class CampaignStatus(str, enum.Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class LeadStatus(str, enum.Enum):
    NEW = "new"
    SCRAPING = "scraping"
    ENRICHED = "enriched"
    ANALYZED = "analyzed"
    PITCH_READY = "pitch_ready"
    AWAITING_APPROVAL = "awaiting_approval"   # HITL mode
    QUEUED = "queued"
    CONTACTED = "contacted"
    REPLIED = "replied"
    PAUSED = "paused"          # circuit-breaker paused
    UNSUBSCRIBED = "unsubscribed"
    BOUNCED = "bounced"
    CONVERTED = "converted"
    MEETING_BOOKED = "meeting_booked"     # calendar webhook confirmed a booking
    MEETING_ATTENDED = "meeting_attended" # meeting ran / not a no-show
    DEAL_CLOSED = "deal_closed"           # won
    NO_SHOW = "no_show"                   # booked but didn't attend


class Channel(str, enum.Enum):
    LINKEDIN_CONNECT = "linkedin_connect"
    LINKEDIN_MESSAGE = "linkedin_message"
    LINKEDIN_INMAIL = "linkedin_inmail"
    COLD_EMAIL = "cold_email"


class DispatchStatus(str, enum.Enum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    SCHEDULED = "scheduled"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"
    CANCELLED = "cancelled"


class SentimentLabel(str, enum.Enum):
    POSITIVE = "positive"
    INFO_REQUESTED = "info_requested"
    OBJECTION = "objection"
    NOT_INTERESTED = "not_interested"
    NEUTRAL = "neutral"
    OUT_OF_OFFICE = "out_of_office"


class EventType(str, enum.Enum):
    SENT = "sent"
    DELIVERED = "delivered"
    OPENED = "opened"
    CLICKED = "clicked"
    REPLIED = "replied"
    BOUNCED = "bounced"
    CONNECTION_ACCEPTED = "connection_accepted"
    SEQUENCE_PAUSED = "sequence_paused"
    BOOKED_CALL = "booked_call"
    MEETING_ATTENDED = "meeting_attended"
    MEETING_NO_SHOW = "meeting_no_show"
    DEAL_CLOSED = "deal_closed"
    PAYMENT_RECEIVED = "payment_received"
    CRM_SYNCED = "crm_synced"


class CredentialKind(str, enum.Enum):
    LINKEDIN_SESSION = "linkedin_session"     # li_at cookie / session token
    SMTP = "smtp"
    API_KEY = "api_key"
    PROXY = "proxy"
    WEBHOOK_SECRET = "webhook_secret"


class AgentName(str, enum.Enum):
    PROFILER = "agent_1_profiler"
    GAP_ANALYST = "agent_2_gap_identifier"
    PITCH_SYNTH = "agent_3_pitch_synthesis"
    CIRCUIT_BREAKER = "agent_4_sentiment"
    PROSPECT_SCOUT = "agent_5_prospect_scout"


class ProspectStatus(str, enum.Enum):
    DISCOVERED = "discovered"          # agent found + signal-scored
    SHORTLISTED = "shortlisted"        # user picked it for invitation
    INVITE_DRAFTED = "invite_drafted"  # letter generated, awaiting review
    INVITED = "invited"                # promoted to a lead + dispatched
    DECLINED = "declined"              # user discarded


# ---------------------------------------------------------------- tenancy


class Tenant(Base, TimestampMixin):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    company_name: Mapped[str] = mapped_column(String(255))
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    plan_tier: Mapped[PlanTier] = mapped_column(Enum(PlanTier), default=PlanTier.STARTER)
    stripe_customer_id: Mapped[str | None] = mapped_column(String(120), index=True)
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(120))
    credit_balance: Mapped[int] = mapped_column(Integer, default=0)
    hitl_mode: Mapped[bool] = mapped_column(Boolean, default=True)  # manual approval drawer default ON
    settings_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # first payment → welcome sent

    users: Mapped[list["User"]] = relationship(back_populates="tenant", cascade="all, delete-orphan")
    campaigns: Mapped[list["Campaign"]] = relationship(back_populates="tenant")


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), default="admin")  # admin | member | viewer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)

    tenant: Mapped[Tenant] = relationship(back_populates="users")


# ---------------------------------------------------------------- campaigns & leads


class Campaign(Base, TimestampMixin):
    __tablename__ = "campaigns"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255))
    target_icp_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[CampaignStatus] = mapped_column(Enum(CampaignStatus), default=CampaignStatus.DRAFT)
    linkedin_daily_cap: Mapped[int] = mapped_column(Integer, default=18)
    email_daily_cap: Mapped[int] = mapped_column(Integer, default=50)
    schedule_window_json: Mapped[dict] = mapped_column(JSONB, default=dict)  # tz, weekdays, hours
    sequence_json: Mapped[dict] = mapped_column(JSONB, default=dict)         # step list w/ fallback

    tenant: Mapped[Tenant] = relationship(back_populates="campaigns")
    leads: Mapped[list["Lead"]] = relationship(back_populates="campaign")


class Lead(Base, TimestampMixin):
    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint("campaign_id", "linkedin_url", name="uq_lead_campaign_li"),
        Index("ix_leads_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), index=True
    )
    linkedin_url: Mapped[str | None] = mapped_column(String(512))
    corporate_email: Mapped[str | None] = mapped_column(String(320), index=True)
    first_name: Mapped[str | None] = mapped_column(String(120))
    last_name: Mapped[str | None] = mapped_column(String(120))
    title: Mapped[str | None] = mapped_column(String(255))
    company_name: Mapped[str | None] = mapped_column(String(255))
    company_domain: Mapped[str | None] = mapped_column(String(255), index=True)
    status: Mapped[LeadStatus] = mapped_column(Enum(LeadStatus), default=LeadStatus.NEW, index=True)
    source: Mapped[str] = mapped_column(String(64), default="csv")  # csv | linkedin_url | webhook
    priority_score: Mapped[int] = mapped_column(Integer, default=0)
    # deliverability + compliance enrichment fields
    email_verification: Mapped[str] = mapped_column(String(16), default="unverified")  # unverified|valid|risky|invalid
    timezone: Mapped[str | None] = mapped_column(String(64))        # IANA tz for send-time opt
    country: Mapped[str | None] = mapped_column(String(2))          # ISO-3166 alpha-2 → compliance regime
    custom_fields: Mapped[dict] = mapped_column(JSONB, default=dict)  # CSV columns we don't model

    campaign: Mapped[Campaign] = relationship(back_populates="leads")
    intelligence: Mapped["LeadIntelligence"] = relationship(
        back_populates="lead", uselist=False, cascade="all, delete-orphan"
    )
    pitches: Mapped[list["OutreachPitch"]] = relationship(back_populates="lead")


class LeadIntelligence(Base, TimestampMixin):
    __tablename__ = "lead_intelligence"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), unique=True, index=True
    )
    scraped_raw_data: Mapped[dict] = mapped_column(JSONB, default=dict)   # profile, posts, company
    tech_stack_json: Mapped[list] = mapped_column(JSONB, default=list)    # ["React", "AWS", ...]
    news_signals: Mapped[list] = mapped_column(JSONB, default=list)       # press/funding/launches
    identified_gaps: Mapped[list] = mapped_column(JSONB, default=list)    # structured gap findings
    intent_signals: Mapped[list] = mapped_column(JSONB, default=list)     # third-party intent (Bombora/G2…)
    vector_ids: Mapped[list] = mapped_column(JSONB, default=list)         # Qdrant point ids
    profile_checksum: Mapped[str | None] = mapped_column(String(64))

    lead: Mapped[Lead] = relationship(back_populates="intelligence")


class OutreachPitch(Base, TimestampMixin):
    __tablename__ = "outreach_pitches"
    __table_args__ = (Index("ix_pitches_tenant_status", "tenant_id", "dispatch_status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), index=True
    )
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), index=True
    )
    step: Mapped[int] = mapped_column(Integer, default=1)
    channel: Mapped[Channel] = mapped_column(Enum(Channel))
    subject: Mapped[str | None] = mapped_column(String(512))
    icebreaker_text: Mapped[str] = mapped_column(Text)
    gap_observation_text: Mapped[str] = mapped_column(Text, default="")
    cta_text: Mapped[str] = mapped_column(Text, default="")
    full_body_text: Mapped[str] = mapped_column(Text)
    dispatch_status: Mapped[DispatchStatus] = mapped_column(
        Enum(DispatchStatus), default=DispatchStatus.DRAFT, index=True
    )
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    external_message_id: Mapped[str | None] = mapped_column(String(255))
    llm_trace: Mapped[dict] = mapped_column(JSONB, default=dict)  # citations, tokens, model
    variant: Mapped[str] = mapped_column(String(8), default="A")  # A/B test bucket
    mailbox_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mailboxes.id", ondelete="SET NULL"), index=True
    )

    lead: Mapped[Lead] = relationship(back_populates="pitches")
    events: Mapped[list["EngagementLog"]] = relationship(back_populates="pitch")


class EngagementLog(Base):
    __tablename__ = "engagement_logs"
    __table_args__ = (Index("ix_engagement_tenant_ts", "tenant_id", "timestamp"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    pitch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_pitches.id", ondelete="SET NULL"), index=True
    )
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="SET NULL"), index=True
    )
    event_type: Mapped[EventType] = mapped_column(Enum(EventType), index=True)
    sentiment_label: Mapped[SentimentLabel | None] = mapped_column(Enum(SentimentLabel))
    response_text: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)

    pitch: Mapped[OutreachPitch] = relationship(back_populates="events")


# ---------------------------------------------------------------- system tables


class CredentialsVault(Base, TimestampMixin):
    """AES-256-GCM encrypted per-tenant secrets (LinkedIn cookies, SMTP, keys)."""
    __tablename__ = "credentials_vault"
    __table_args__ = (UniqueConstraint("tenant_id", "kind", "label", name="uq_vault_entry"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[CredentialKind] = mapped_column(Enum(CredentialKind))
    label: Mapped[str] = mapped_column(String(120))
    ciphertext: Mapped[bytes] = mapped_column()  # nonce || tag || ciphertext
    last_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UsageLedger(Base):
    """Credit metering: enrichment/pitch debits, Stripe top-up credits."""
    __tablename__ = "usage_ledger"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    delta: Mapped[int] = mapped_column(Integer)           # negative = debit
    reason: Mapped[str] = mapped_column(String(64))        # enrichment | pitch | topup | refund
    ref_id: Mapped[str | None] = mapped_column(String(120))  # lead_id / stripe event
    balance_after: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class DeduplicationRegistry(Base):
    """90-day dedup window across the tenant — any lead seen stays blocked."""
    __tablename__ = "dedup_registry"
    __table_args__ = (
        UniqueConstraint("tenant_id", "identity_key", name="uq_dedup_identity"),
        Index("ix_dedup_seen", "tenant_id", "last_seen_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    identity_key: Mapped[str] = mapped_column(String(512))   # sha256(email|li_url)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class WebhookEndpoint(Base, TimestampMixin):
    __tablename__ = "webhook_endpoints"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    url: Mapped[str] = mapped_column(String(1024))
    provider: Mapped[str] = mapped_column(String(32))      # slack | hubspot | zapier | calendly | custom
    subscribed_events: Mapped[list] = mapped_column(JSONB, default=list)
    secret: Mapped[str] = mapped_column(String(120))        # HMAC signing secret (vault-backed ref ok)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


# ---------------------------------------------------------------- growth tables


class Mailbox(Base, TimestampMixin):
    """Sending mailbox for rotation — SMTP creds live encrypted in the vault
    (credential_id), never inline."""
    __tablename__ = "mailboxes"
    __table_args__ = (UniqueConstraint("tenant_id", "email_address", name="uq_mailbox_addr"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    label: Mapped[str] = mapped_column(String(120))
    email_address: Mapped[str] = mapped_column(String(320))
    from_name: Mapped[str] = mapped_column(String(255), default="")
    provider: Mapped[str] = mapped_column(String(32), default="smtp")  # smtp | resend | google | microsoft
    smtp_host: Mapped[str | None] = mapped_column(String(255))
    smtp_port: Mapped[int] = mapped_column(Integer, default=587)
    smtp_user: Mapped[str | None] = mapped_column(String(320))
    credential_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("credentials_vault.id", ondelete="SET NULL")
    )
    daily_cap: Mapped[int] = mapped_column(Integer, default=30)
    sends_today: Mapped[int] = mapped_column(Integer, default=0)
    sends_reset_date: Mapped[str | None] = mapped_column(String(10))   # UTC YYYY-MM-DD
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    health: Mapped[str] = mapped_column(String(16), default="good")    # good | warming | degraded
    last_error: Mapped[str | None] = mapped_column(Text)


class SuppressionEntry(Base):
    """Never-contact list: bounced, complained, unsubscribed or manual entries."""
    __tablename__ = "suppression_list"
    __table_args__ = (UniqueConstraint("tenant_id", "value", name="uq_suppression_value"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    value: Mapped[str] = mapped_column(String(320))          # email or domain
    kind: Mapped[str] = mapped_column(String(16), default="email")  # email | domain
    reason: Mapped[str] = mapped_column(String(32))          # bounced | complained | unsubscribed | manual
    source: Mapped[str | None] = mapped_column(String(64))   # resend | imap | user | api
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class AuditLog(Base):
    """Immutable audit trail — who did what, when. Enterprise-tier feature."""
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_tenant_ts", "tenant_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)   # credential.create, pitch.approve, ...
    target_type: Mapped[str | None] = mapped_column(String(64))
    target_id: Mapped[str | None] = mapped_column(String(120))
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class ApiKey(Base, TimestampMixin):
    """Public REST API keys — SHA-256 hashed, prefix shown once at creation."""
    __tablename__ = "api_keys"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    prefix: Mapped[str] = mapped_column(String(16))          # crk_live_AbCd… — display only
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    scopes: Mapped[list] = mapped_column(JSONB, default=list)  # ["leads:read", "campaigns:read", ...]
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TeamInvite(Base, TimestampMixin):
    """Pending seat invitation — token hash + expiry, accepted via /team/accept."""
    __tablename__ = "team_invites"
    __table_args__ = (UniqueConstraint("tenant_id", "email", name="uq_invite_email"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(320), index=True)
    role: Mapped[str] = mapped_column(String(32), default="member")  # member | viewer
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InboxMessage(Base):
    """Unified reply inbox — inbound replies land here for human handling."""
    __tablename__ = "inbox_messages"
    __table_args__ = (Index("ix_inbox_tenant_ts", "tenant_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="SET NULL"), index=True
    )
    pitch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("outreach_pitches.id", ondelete="SET NULL")
    )
    direction: Mapped[str] = mapped_column(String(8), default="inbound")  # inbound | outbound
    channel: Mapped[str] = mapped_column(String(32), default="email")
    from_addr: Mapped[str | None] = mapped_column(String(320))
    subject: Mapped[str | None] = mapped_column(String(512))
    body: Mapped[str] = mapped_column(Text)
    sentiment_label: Mapped[SentimentLabel | None] = mapped_column(Enum(SentimentLabel))
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_draft: Mapped[str | None] = mapped_column(Text)   # AI-drafted reply
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)

    lead: Mapped[Lead] = relationship()


class AgentRunLog(Base):
    """Feeds the dashboard 'Agent Reasoning Terminal'."""
    __tablename__ = "agent_run_logs"
    __table_args__ = (Index("ix_agent_logs_tenant_ts", "tenant_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    agent: Mapped[AgentName] = mapped_column(Enum(AgentName), index=True)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    level: Mapped[str] = mapped_column(String(16), default="info")  # info | warn | error | success
    message: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class Meeting(Base, TimestampMixin):
    """A booked meeting — created by the Calendly/calendar webhook, moved
    through booked → attended|no_show|cancelled, and finally deal_closed."""
    __tablename__ = "meetings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(40), default="calendly")
    external_event_uri: Mapped[str | None] = mapped_column(String(512), index=True)
    invitee_email: Mapped[str | None] = mapped_column(String(320))
    scheduled_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scheduled_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    meeting_url: Mapped[str | None] = mapped_column(String(1024))
    # booked | attended | no_show | cancelled | closed
    status: Mapped[str] = mapped_column(String(24), default="booked", index=True)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)

    lead: Mapped[Lead] = relationship()


class Payment(Base, TimestampMixin):
    """Revenue event ledger — written by the Stripe webhook handler; feeds the
    command-center revenue card."""
    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="SET NULL"), index=True
    )
    stripe_object_id: Mapped[str] = mapped_column(String(120), index=True)   # cs_/in_ id
    kind: Mapped[str] = mapped_column(String(32))   # subscription | credit_topup | invoice | renewal
    amount_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(8), default="usd")
    status: Mapped[str] = mapped_column(String(32), default="paid")
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)


# ---------------------------------------------------------------- prospect scout


class DiscoveryRun(Base, TimestampMixin):
    """One Prospect-Scout sweep: agents search licensed sources for ICP-fit
    people, then scan each company for live need signals."""
    __tablename__ = "discovery_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255), default="Prospect discovery")
    query_json: Mapped[dict] = mapped_column(JSONB, default=dict)  # ProviderQuery + offer_context + need_terms
    provider: Mapped[str | None] = mapped_column(String(40))       # apollo | pdl | linkedin_search
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)  # queued|running|done|failed
    found: Mapped[int] = mapped_column(Integer, default=0)
    scored: Mapped[int] = mapped_column(Integer, default=0)
    shortlisted: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    prospects: Mapped[list["DiscoveredProspect"]] = relationship(back_populates="run")


class DiscoveredProspect(Base, TimestampMixin):
    """An agent-discovered person who likely needs the tenant's product —
    scored on live need signals, promoted to a Lead only when invited."""
    __tablename__ = "discovered_prospects"
    __table_args__ = (
        Index("ix_prospects_tenant_status", "tenant_id", "status"),
        Index("ix_prospects_tenant_score", "tenant_id", "need_score"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("discovery_runs.id", ondelete="CASCADE"), index=True
    )
    first_name: Mapped[str | None] = mapped_column(String(120))
    last_name: Mapped[str | None] = mapped_column(String(120))
    corporate_email: Mapped[str | None] = mapped_column(String(320), index=True)
    linkedin_url: Mapped[str | None] = mapped_column(String(512))
    phone: Mapped[str | None] = mapped_column(String(64))
    title: Mapped[str | None] = mapped_column(String(255))
    company_name: Mapped[str | None] = mapped_column(String(255))
    company_domain: Mapped[str | None] = mapped_column(String(255), index=True)
    need_score: Mapped[int] = mapped_column(Integer, default=0)      # 0-100 — how badly they need it
    fit_score: Mapped[int] = mapped_column(Integer, default=0)       # 0-100 — how well they match the ICP
    # [{type, label, detail, evidence}] — detected pain/buying signals
    need_signals: Mapped[list] = mapped_column(JSONB, default=list)
    need_reasoning: Mapped[str | None] = mapped_column(Text)         # agent's plain-English read
    source: Mapped[str] = mapped_column(String(64), default="apollo")
    status: Mapped[ProspectStatus] = mapped_column(
        Enum(ProspectStatus), default=ProspectStatus.DISCOVERED, index=True
    )
    invite_subject: Mapped[str | None] = mapped_column(String(512))
    invite_body: Mapped[str | None] = mapped_column(Text)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="SET NULL"), index=True
    )
    invited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # last time a contact hunt ran for this prospect — None = never hunted
    contact_hunted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    run: Mapped[DiscoveryRun] = relationship(back_populates="prospects")
    lead: Mapped[Lead | None] = relationship()


class ContactCache(Base, TimestampMixin):
    """Per-domain record of a contact hunt: every email/LinkedIn profile the
    agents found published — or the fact that nothing exists — so the same
    domain is never re-scanned inside the freshness window."""
    __tablename__ = "contact_caches"
    __table_args__ = (
        Index("ix_contact_caches_tenant_domain", "tenant_id", "domain", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    domain: Mapped[str] = mapped_column(String(255))
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    emails: Mapped[list] = mapped_column(JSONB, default=list)
    linkedins: Mapped[list] = mapped_column(JSONB, default=list)
    phones: Mapped[list] = mapped_column(JSONB, default=list)
    company_name: Mapped[str | None] = mapped_column(String(255))
    # company domains listed on this site when it's a directory/job board
    directory: Mapped[list] = mapped_column(JSONB, default=list)


# ============================================================ marketplace


class ListingType(str, enum.Enum):
    SELL = "sell"
    BUY = "buy"


class ListingStatus(str, enum.Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    CLOSED = "closed"


class DealStatus(str, enum.Enum):
    INQUIRY = "inquiry"
    NEGOTIATING = "negotiating"
    CLOSED_WON = "closed_won"
    CLOSED_LOST = "closed_lost"


class RecStatus(str, enum.Enum):
    NEW = "new"
    SAVED = "saved"
    DISMISSED = "dismissed"
    CONNECTED = "connected"


class MarketplaceListing(Base, TimestampMixin):
    """A buy-side request or sell-side offering on the B2B marketplace.

    Cross-tenant by design (a marketplace matches different companies), so
    NO Row-Level-Security on this table — the service layer enforces
    ownership for writes and `active` visibility for reads. Embeddings are
    JSONB float arrays; swap to pgvector `vector(1536)` when the extension
    is available on the deployment's Postgres.
    """
    __tablename__ = "marketplace_listings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )   # None when created via API key (keys aren't users)
    listing_type: Mapped[ListingType] = mapped_column(Enum(ListingType), index=True)
    title: Mapped[str] = mapped_column(String(255))
    category: Mapped[str | None] = mapped_column(String(120), index=True)
    description: Mapped[str] = mapped_column(Text)
    pricing_model: Mapped[str | None] = mapped_column(String(120))
    target_icp: Mapped[str | None] = mapped_column(Text)
    embedding: Mapped[list | None] = mapped_column(JSONB)   # float[1536]
    status: Mapped[ListingStatus] = mapped_column(
        Enum(ListingStatus), default=ListingStatus.ACTIVE, index=True
    )
    company_name: Mapped[str | None] = mapped_column(String(255))
    company_domain: Mapped[str | None] = mapped_column(String(255), index=True)

    tenant: Mapped[Tenant] = relationship()
    deals: Mapped[list["MarketplaceDeal"]] = relationship(
        back_populates="listing", cascade="all, delete-orphan"
    )


class MarketplaceDeal(Base):
    """An inquiry/negotiation between the buyer tenant and seller tenant
    over one listing. No RLS — visible to both parties via service-layer
    filtering on buyer_tenant_id / seller_tenant_id."""
    __tablename__ = "marketplace_deals"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    listing_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("marketplace_listings.id", ondelete="CASCADE"),
        index=True
    )
    buyer_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    seller_tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    buyer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    status: Mapped[DealStatus] = mapped_column(
        Enum(DealStatus), default=DealStatus.INQUIRY, index=True
    )
    message: Mapped[str | None] = mapped_column(Text)       # opening inquiry
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )

    listing: Mapped[MarketplaceListing] = relationship(back_populates="deals")


# ------------------------------------------------------- growth engine


class CompanyIntelligence(Base):
    """Global enrichment moat — public-web metadata per company domain,
    shared across tenants (it is scraped public data, not tenant data).
    No tenant_id, no RLS."""
    __tablename__ = "company_intelligence"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    domain: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    company_name: Mapped[str | None] = mapped_column(String(255))
    industry: Mapped[str | None] = mapped_column(String(160), index=True)
    employee_count: Mapped[int | None] = mapped_column(Integer)
    tech_stack: Mapped[list] = mapped_column(JSONB, default=list)
    scraped_raw_text: Mapped[str | None] = mapped_column(Text)
    business_summary: Mapped[str | None] = mapped_column(Text)
    summary_embedding: Mapped[list | None] = mapped_column(JSONB)  # float[1536]
    last_enriched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class GrowthRecommendation(Base, TimestampMixin):
    """AI-generated business development opportunity for one tenant —
    ranked match against a marketplace listing or an enriched company.
    Tenant-private: RLS enabled in migration 0012."""
    __tablename__ = "growth_recommendations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    target_intel_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company_intelligence.id", ondelete="SET NULL"), index=True
    )
    listing_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("marketplace_listings.id", ondelete="SET NULL"), index=True
    )
    match_score: Mapped[float] = mapped_column(default=0.0)   # 0-100
    match_reason: Mapped[str | None] = mapped_column(Text)
    recommended_action: Mapped[str | None] = mapped_column(Text)
    suggested_pitch: Mapped[str | None] = mapped_column(Text)
    target_name: Mapped[str | None] = mapped_column(String(255))
    target_domain: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[RecStatus] = mapped_column(
        Enum(RecStatus), default=RecStatus.NEW, index=True
    )

    target: Mapped[CompanyIntelligence | None] = relationship()
    listing: Mapped[MarketplaceListing | None] = relationship()


# ------------------------------------------------- intent orchestrator


class IntentPrompt(Base):
    """One natural-language business request submitted to the orchestrator.
    progress_events is a JSONB list of {step, detail, ts} dicts appended by
    the worker — the SSE endpoint polls it (same pattern as agent-logs)."""
    __tablename__ = "intent_prompts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    raw_prompt: Mapped[str] = mapped_column(Text)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("external_projects.id", ondelete="SET NULL"), index=True
    )
    classified_intent: Mapped[str | None] = mapped_column(String(50))
    extracted_parameters: Mapped[dict] = mapped_column(JSONB, default=dict)
    prompt_embedding: Mapped[list | None] = mapped_column(JSONB)  # float[1536]
    status: Mapped[str] = mapped_column(String(20), default="processing", index=True)
    progress_events: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    matches: Mapped[list["IntentMatchResult"]] = relationship(
        back_populates="prompt", cascade="all, delete-orphan")


class IntentMatchResult(Base):
    """One ranked match produced for an intent prompt — against
    company_intelligence, marketplace_listings, or discovered prospects."""
    __tablename__ = "intent_match_results"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    prompt_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("intent_prompts.id", ondelete="CASCADE"),
        index=True
    )
    matched_entity_type: Mapped[str] = mapped_column(String(50))   # candidate|investor|vendor|listing
    matched_entity_data: Mapped[dict] = mapped_column(JSONB, default=dict)
    match_score: Mapped[float] = mapped_column(default=0.0)        # 0.0-1.0
    match_reasoning: Mapped[str | None] = mapped_column(Text)
    recommended_action: Mapped[str | None] = mapped_column(String(50))  # send_pitch|book_call|export_lead
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    prompt: Mapped[IntentPrompt] = relationship(back_populates="matches")


# ------------------------------------------------- universal engine


class ExternalProject(Base):
    """A software product/project the engine operates on behalf of —
    ingested from a URL, GitHub repo, or pasted description."""
    __tablename__ = "external_projects"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    source_app_id: Mapped[str | None] = mapped_column(String(100))  # embedder's app id
    project_name: Mapped[str | None] = mapped_column(String(255))
    project_url: Mapped[str | None] = mapped_column(Text)
    raw_description: Mapped[str | None] = mapped_column(Text)
    extracted_icp: Mapped[dict] = mapped_column(JSONB, default=dict)
    project_embedding: Mapped[list | None] = mapped_column(JSONB)   # float[1536]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TargetMatch(Base):
    """One outreach target selected by the universal engine for a prompt —
    carries the contact email + outreach lifecycle (pending → sent →
    replied → booked)."""
    __tablename__ = "target_matches"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    prompt_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("intent_prompts.id", ondelete="CASCADE"),
        index=True
    )
    entity_type: Mapped[str] = mapped_column(String(50))   # investor|candidate|buyer|vendor
    entity_name: Mapped[str | None] = mapped_column(String(255))
    entity_email: Mapped[str | None] = mapped_column(String(320), index=True)
    entity_domain: Mapped[str | None] = mapped_column(String(255))
    entity_data: Mapped[dict] = mapped_column(JSONB, default=dict)
    match_score: Mapped[float] = mapped_column(default=0.0)   # 0.0-1.0
    reasoning: Mapped[str | None] = mapped_column(Text)
    pitch_text: Mapped[str | None] = mapped_column(Text)
    # pending | sent | replied | booked | failed | suppressed
    outreach_status: Mapped[str] = mapped_column(String(50), default="pending", index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class BookedMeeting(Base):
    """A meeting auto-booked by the engine — written when a positive reply
    triggers slot selection + calendar insert (or a Calendly booking is
    attributed back to a target match)."""
    __tablename__ = "booked_meetings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    target_match_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("target_matches.id", ondelete="SET NULL"),
        index=True
    )
    prospect_email: Mapped[str | None] = mapped_column(String(320))
    meeting_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    calendar_event_id: Mapped[str | None] = mapped_column(Text)
    meeting_url: Mapped[str | None] = mapped_column(String(1024))
    provider: Mapped[str] = mapped_column(String(40), default="google_calendar")
    # confirmed | attended | no_show | cancelled
    meeting_status: Mapped[str] = mapped_column(String(50), default="confirmed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


__all__ = [
    "AgentName", "AgentRunLog", "ApiKey", "AuditLog", "Base", "Campaign",
    "CampaignStatus", "Channel", "CredentialKind", "CredentialsVault",
    "DeduplicationRegistry", "DiscoveredProspect", "DiscoveryRun",
    "DispatchStatus", "EngagementLog", "EventType",
    "InboxMessage", "Lead", "LeadIntelligence", "LeadStatus", "Mailbox",
    "Meeting", "OutreachPitch", "Payment", "PlanTier", "ProspectStatus",
    "SentimentLabel",
    "SuppressionEntry", "TeamInvite", "Tenant", "UsageLedger", "User",
    "WebhookEndpoint",
    "CompanyIntelligence", "DealStatus", "GrowthRecommendation",
    "ListingStatus", "ListingType", "MarketplaceDeal", "MarketplaceListing",
    "RecStatus",
    "IntentMatchResult", "IntentPrompt",
    "BookedMeeting", "ExternalProject", "TargetMatch",
]
