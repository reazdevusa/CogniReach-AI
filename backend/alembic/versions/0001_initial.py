"""initial schema + tenant RLS policies

Revision ID: 0001_initial
Revises:
Create Date: 2026-09-23
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

TENANT_TABLES = [
    "users", "campaigns", "leads", "lead_intelligence", "outreach_pitches",
    "engagement_logs", "credentials_vault", "usage_ledger",
    "dedup_registry", "webhook_endpoints", "agent_run_logs",
]


def upgrade() -> None:
    plan_tier = sa.Enum("STARTER", "PRO", "ENTERPRISE", name="plantier")
    campaign_status = sa.Enum("DRAFT", "ACTIVE", "PAUSED", "COMPLETED", "ARCHIVED", name="campaignstatus")
    lead_status = sa.Enum(
        "NEW", "SCRAPING", "ENRICHED", "ANALYZED", "PITCH_READY", "AWAITING_APPROVAL",
        "QUEUED", "CONTACTED", "REPLIED", "PAUSED", "UNSUBSCRIBED", "BOUNCED", "CONVERTED",
        name="leadstatus",
    )
    channel = sa.Enum("LINKEDIN_CONNECT", "LINKEDIN_MESSAGE", "LINKEDIN_INMAIL", "COLD_EMAIL", name="channel")
    dispatch_status = sa.Enum(
        "DRAFT", "PENDING_APPROVAL", "APPROVED", "SCHEDULED", "SENT", "DELIVERED",
        "FAILED", "CANCELLED", name="dispatchstatus",
    )
    sentiment = sa.Enum(
        "POSITIVE", "INFO_REQUESTED", "OBJECTION", "NOT_INTERESTED", "NEUTRAL",
        "OUT_OF_OFFICE", name="sentimentlabel",
    )
    event_type = sa.Enum(
        "SENT", "DELIVERED", "OPENED", "CLICKED", "REPLIED", "BOUNCED",
        "CONNECTION_ACCEPTED", "SEQUENCE_PAUSED", "BOOKED_CALL", name="eventtype",
    )
    cred_kind = sa.Enum(
        "LINKEDIN_SESSION", "SMTP", "API_KEY", "PROXY", "WEBHOOK_SECRET", name="credentialkind",
    )
    agent_name = sa.Enum(
        "PROFILER", "GAP_ANALYST", "PITCH_SYNTH", "CIRCUIT_BREAKER", name="agentname",
    )

    op.create_table(
        "tenants",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_name", sa.String(255), nullable=False),
        sa.Column("slug", sa.String(120), nullable=False, unique=True),
        sa.Column("plan_tier", plan_tier, nullable=False),
        sa.Column("stripe_customer_id", sa.String(120)),
        sa.Column("stripe_subscription_id", sa.String(120)),
        sa.Column("credit_balance", sa.Integer, nullable=False, server_default="0"),
        sa.Column("hitl_mode", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("settings_json", pg.JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_tenants_slug", "tenants", ["slug"], unique=True)
    op.create_index("ix_tenants_stripe_customer_id", "tenants", ["stripe_customer_id"])

    op.create_table(
        "users",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(32), nullable=False, server_default="admin"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_users_tenant_id", "users", ["tenant_id"])
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "campaigns",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("target_icp_json", pg.JSONB, server_default="{}"),
        sa.Column("status", campaign_status, nullable=False),
        sa.Column("linkedin_daily_cap", sa.Integer, server_default="18"),
        sa.Column("email_daily_cap", sa.Integer, server_default="50"),
        sa.Column("schedule_window_json", pg.JSONB, server_default="{}"),
        sa.Column("sequence_json", pg.JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_campaigns_tenant_id", "campaigns", ["tenant_id"])

    op.create_table(
        "leads",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("campaign_id", pg.UUID(as_uuid=True), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("linkedin_url", sa.String(512)),
        sa.Column("corporate_email", sa.String(320)),
        sa.Column("first_name", sa.String(120)),
        sa.Column("last_name", sa.String(120)),
        sa.Column("title", sa.String(255)),
        sa.Column("company_name", sa.String(255)),
        sa.Column("company_domain", sa.String(255)),
        sa.Column("status", lead_status, nullable=False),
        sa.Column("source", sa.String(64), server_default="csv"),
        sa.Column("priority_score", sa.Integer, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("campaign_id", "linkedin_url", name="uq_lead_campaign_li"),
    )
    op.create_index("ix_leads_tenant_id", "leads", ["tenant_id"])
    op.create_index("ix_leads_campaign_id", "leads", ["campaign_id"])
    op.create_index("ix_leads_status", "leads", ["status"])
    op.create_index("ix_leads_corporate_email", "leads", ["corporate_email"])
    op.create_index("ix_leads_company_domain", "leads", ["company_domain"])
    op.create_index("ix_leads_tenant_status", "leads", ["tenant_id", "status"])

    op.create_table(
        "lead_intelligence",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lead_id", pg.UUID(as_uuid=True), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("scraped_raw_data", pg.JSONB, server_default="{}"),
        sa.Column("tech_stack_json", pg.JSONB, server_default="[]"),
        sa.Column("news_signals", pg.JSONB, server_default="[]"),
        sa.Column("identified_gaps", pg.JSONB, server_default="[]"),
        sa.Column("vector_ids", pg.JSONB, server_default="[]"),
        sa.Column("profile_checksum", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_lead_intelligence_tenant_id", "lead_intelligence", ["tenant_id"])
    op.create_index("ix_lead_intelligence_lead_id", "lead_intelligence", ["lead_id"], unique=True)

    op.create_table(
        "outreach_pitches",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lead_id", pg.UUID(as_uuid=True), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False),
        sa.Column("campaign_id", pg.UUID(as_uuid=True), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("step", sa.Integer, server_default="1"),
        sa.Column("channel", channel, nullable=False),
        sa.Column("subject", sa.String(512)),
        sa.Column("icebreaker_text", sa.Text, nullable=False),
        sa.Column("gap_observation_text", sa.Text, server_default=""),
        sa.Column("cta_text", sa.Text, server_default=""),
        sa.Column("full_body_text", sa.Text, nullable=False),
        sa.Column("dispatch_status", dispatch_status, nullable=False),
        sa.Column("scheduled_for", sa.DateTime(timezone=True)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("external_message_id", sa.String(255)),
        sa.Column("llm_trace", pg.JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_outreach_pitches_tenant_id", "outreach_pitches", ["tenant_id"])
    op.create_index("ix_outreach_pitches_lead_id", "outreach_pitches", ["lead_id"])
    op.create_index("ix_outreach_pitches_campaign_id", "outreach_pitches", ["campaign_id"])
    op.create_index("ix_outreach_pitches_dispatch_status", "outreach_pitches", ["dispatch_status"])
    op.create_index("ix_outreach_pitches_scheduled_for", "outreach_pitches", ["scheduled_for"])
    op.create_index("ix_pitches_tenant_status", "outreach_pitches", ["tenant_id", "dispatch_status"])

    op.create_table(
        "engagement_logs",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("pitch_id", pg.UUID(as_uuid=True), sa.ForeignKey("outreach_pitches.id", ondelete="SET NULL")),
        sa.Column("lead_id", pg.UUID(as_uuid=True), sa.ForeignKey("leads.id", ondelete="SET NULL")),
        sa.Column("event_type", event_type, nullable=False),
        sa.Column("sentiment_label", sentiment),
        sa.Column("response_text", sa.Text),
        sa.Column("meta", pg.JSONB, server_default="{}"),
        sa.Column("timestamp", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_engagement_logs_tenant_id", "engagement_logs", ["tenant_id"])
    op.create_index("ix_engagement_logs_pitch_id", "engagement_logs", ["pitch_id"])
    op.create_index("ix_engagement_logs_lead_id", "engagement_logs", ["lead_id"])
    op.create_index("ix_engagement_logs_event_type", "engagement_logs", ["event_type"])
    op.create_index("ix_engagement_logs_timestamp", "engagement_logs", ["timestamp"])
    op.create_index("ix_engagement_tenant_ts", "engagement_logs", ["tenant_id", "timestamp"])

    op.create_table(
        "credentials_vault",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", cred_kind, nullable=False),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("ciphertext", sa.LargeBinary, nullable=False),
        sa.Column("last_rotated_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "kind", "label", name="uq_vault_entry"),
    )
    op.create_index("ix_credentials_vault_tenant_id", "credentials_vault", ["tenant_id"])

    op.create_table(
        "usage_ledger",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("delta", sa.Integer, nullable=False),
        sa.Column("reason", sa.String(64), nullable=False),
        sa.Column("ref_id", sa.String(120)),
        sa.Column("balance_after", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_usage_ledger_tenant_id", "usage_ledger", ["tenant_id"])
    op.create_index("ix_usage_ledger_created_at", "usage_ledger", ["created_at"])

    op.create_table(
        "dedup_registry",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("identity_key", sa.String(512), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "identity_key", name="uq_dedup_identity"),
    )
    op.create_index("ix_dedup_registry_tenant_id", "dedup_registry", ["tenant_id"])
    op.create_index("ix_dedup_seen", "dedup_registry", ["tenant_id", "last_seen_at"])

    op.create_table(
        "webhook_endpoints",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("url", sa.String(1024), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("subscribed_events", pg.JSONB, server_default="[]"),
        sa.Column("secret", sa.String(120), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_webhook_endpoints_tenant_id", "webhook_endpoints", ["tenant_id"])

    op.create_table(
        "agent_run_logs",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent", agent_name, nullable=False),
        sa.Column("lead_id", pg.UUID(as_uuid=True)),
        sa.Column("level", sa.String(16), server_default="info"),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("meta", pg.JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_agent_run_logs_tenant_id", "agent_run_logs", ["tenant_id"])
    op.create_index("ix_agent_run_logs_agent", "agent_run_logs", ["agent"])
    op.create_index("ix_agent_run_logs_lead_id", "agent_run_logs", ["lead_id"])
    op.create_index("ix_agent_run_logs_created_at", "agent_run_logs", ["created_at"])
    op.create_index("ix_agent_logs_tenant_ts", "agent_run_logs", ["tenant_id", "created_at"])

    # ---- Row-Level Security: hard tenant isolation at the DB layer ----
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        # Policy: sessions that SET app.tenant_id are locked to that tenant.
        # Sessions where the GUC is unset (Celery workers, /auth/register,
        # inbound webhooks) act as the trusted internal service role.
        op.execute(
            f"""
            CREATE POLICY tenant_isolation_{table} ON {table}
            USING (
                NULLIF(current_setting('app.tenant_id', true), '') IS NULL
                OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
            )
            WITH CHECK (
                NULLIF(current_setting('app.tenant_id', true), '') IS NULL
                OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
            )
            """
        )


def downgrade() -> None:
    for table in TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON {table}")
    for table in reversed(TENANT_TABLES):
        op.drop_table(table)
    op.drop_table("tenants")
    for enum_name in [
        "plantier", "campaignstatus", "leadstatus", "channel", "dispatchstatus",
        "sentimentlabel", "eventtype", "credentialkind", "agentname",
    ]:
        op.execute(f"DROP TYPE IF EXISTS {enum_name}")
