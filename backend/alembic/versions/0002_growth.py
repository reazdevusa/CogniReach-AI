"""growth schema — mailboxes, suppression, audit, api keys, team invites, inbox

Revision ID: 0002_growth
Revises: 0001_initial
Create Date: 2026-09-25
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "0002_growth"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

NEW_TENANT_TABLES = [
    "mailboxes", "suppression_list", "audit_logs", "api_keys",
    "team_invites", "inbox_messages",
]


def _rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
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


def upgrade() -> None:
    # ---- column additions --------------------------------------------------
    op.add_column("leads", sa.Column("email_verification", sa.String(16), server_default="unverified"))
    op.add_column("leads", sa.Column("timezone", sa.String(64)))
    op.add_column("leads", sa.Column("country", sa.String(2)))
    op.add_column("leads", sa.Column("custom_fields", pg.JSONB, server_default="{}"))
    op.add_column("outreach_pitches", sa.Column("variant", sa.String(8), server_default="A"))
    op.add_column("outreach_pitches", sa.Column("mailbox_id", pg.UUID(as_uuid=True)))

    # ---- mailboxes ----------------------------------------------------------
    op.create_table(
        "mailboxes",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("email_address", sa.String(320), nullable=False),
        sa.Column("from_name", sa.String(255), server_default=""),
        sa.Column("provider", sa.String(32), server_default="smtp"),
        sa.Column("smtp_host", sa.String(255)),
        sa.Column("smtp_port", sa.Integer, server_default="587"),
        sa.Column("smtp_user", sa.String(320)),
        sa.Column("credential_id", pg.UUID(as_uuid=True),
                  sa.ForeignKey("credentials_vault.id", ondelete="SET NULL")),
        sa.Column("daily_cap", sa.Integer, server_default="30"),
        sa.Column("sends_today", sa.Integer, server_default="0"),
        sa.Column("sends_reset_date", sa.String(10)),
        sa.Column("is_active", sa.Boolean, server_default=sa.true()),
        sa.Column("health", sa.String(16), server_default="good"),
        sa.Column("last_error", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "email_address", name="uq_mailbox_addr"),
    )
    op.create_index("ix_mailboxes_tenant_id", "mailboxes", ["tenant_id"])

    # ---- suppression --------------------------------------------------------
    op.create_table(
        "suppression_list",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("value", sa.String(320), nullable=False),
        sa.Column("kind", sa.String(16), server_default="email"),
        sa.Column("reason", sa.String(32), nullable=False),
        sa.Column("source", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "value", name="uq_suppression_value"),
    )
    op.create_index("ix_suppression_list_tenant_id", "suppression_list", ["tenant_id"])
    op.create_index("ix_suppression_list_created_at", "suppression_list", ["created_at"])

    # ---- audit log ----------------------------------------------------------
    op.create_table(
        "audit_logs",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", pg.UUID(as_uuid=True)),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("target_type", sa.String(64)),
        sa.Column("target_id", sa.String(120)),
        sa.Column("meta", pg.JSONB, server_default="{}"),
        sa.Column("ip", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_audit_logs_tenant_id", "audit_logs", ["tenant_id"])
    op.create_index("ix_audit_logs_user_id", "audit_logs", ["user_id"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])
    op.create_index("ix_audit_tenant_ts", "audit_logs", ["tenant_id", "created_at"])

    # ---- api keys -----------------------------------------------------------
    op.create_table(
        "api_keys",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("prefix", sa.String(16), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("scopes", pg.JSONB, server_default="[]"),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("is_active", sa.Boolean, server_default=sa.true()),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_api_keys_tenant_id", "api_keys", ["tenant_id"])
    op.create_index("ix_api_keys_key_hash", "api_keys", ["key_hash"], unique=True)

    # ---- team invites -------------------------------------------------------
    op.create_table(
        "team_invites",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("role", sa.String(32), server_default="member"),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("invited_by", pg.UUID(as_uuid=True)),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "email", name="uq_invite_email"),
    )
    op.create_index("ix_team_invites_tenant_id", "team_invites", ["tenant_id"])
    op.create_index("ix_team_invites_email", "team_invites", ["email"])
    op.create_index("ix_team_invites_token_hash", "team_invites", ["token_hash"])

    # ---- inbox --------------------------------------------------------------
    sentiment = pg.ENUM(
        "POSITIVE", "INFO_REQUESTED", "OBJECTION", "NOT_INTERESTED", "NEUTRAL",
        "OUT_OF_OFFICE", name="sentimentlabel", create_type=False,
    )
    op.create_table(
        "inbox_messages",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lead_id", pg.UUID(as_uuid=True), sa.ForeignKey("leads.id", ondelete="SET NULL")),
        sa.Column("pitch_id", pg.UUID(as_uuid=True), sa.ForeignKey("outreach_pitches.id", ondelete="SET NULL")),
        sa.Column("direction", sa.String(8), server_default="inbound"),
        sa.Column("channel", sa.String(32), server_default="email"),
        sa.Column("from_addr", sa.String(320)),
        sa.Column("subject", sa.String(512)),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("sentiment_label", sentiment),
        sa.Column("is_read", sa.Boolean, server_default=sa.false()),
        sa.Column("ai_draft", sa.Text),
        sa.Column("handled_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_inbox_messages_tenant_id", "inbox_messages", ["tenant_id"])
    op.create_index("ix_inbox_messages_lead_id", "inbox_messages", ["lead_id"])
    op.create_index("ix_inbox_messages_created_at", "inbox_messages", ["created_at"])
    op.create_index("ix_inbox_tenant_ts", "inbox_messages", ["tenant_id", "created_at"])

    # pitch.mailbox_id FK (created after mailboxes table exists)
    op.create_foreign_key(
        "fk_pitches_mailbox", "outreach_pitches", "mailboxes",
        ["mailbox_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index("ix_outreach_pitches_mailbox_id", "outreach_pitches", ["mailbox_id"])

    # ---- RLS on all new tenant tables --------------------------------------
    for table in NEW_TENANT_TABLES:
        _rls(table)


def downgrade() -> None:
    for table in NEW_TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON {table}")
    op.drop_constraint("fk_pitches_mailbox", "outreach_pitches", type_="foreignkey")
    for table in reversed(NEW_TENANT_TABLES):
        op.drop_table(table)
    op.drop_column("outreach_pitches", "mailbox_id")
    op.drop_column("outreach_pitches", "variant")
    op.drop_column("leads", "custom_fields")
    op.drop_column("leads", "country")
    op.drop_column("leads", "timezone")
    op.drop_column("leads", "email_verification")
