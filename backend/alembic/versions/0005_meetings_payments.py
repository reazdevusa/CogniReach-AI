"""meeting lifecycle + payments ledger + tenant.onboarded_at

Revision ID: 0005_meetings_payments
Revises: 0004_intent_signals
Create Date: 2026-09-26
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0005_meetings_payments"
down_revision = "0004_intent_signals"
branch_labels = None
depends_on = None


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
    # --- new lead statuses (meeting lifecycle) — SQLAlchemy stores member NAMES ---
    for v in ("MEETING_BOOKED", "MEETING_ATTENDED", "DEAL_CLOSED", "NO_SHOW"):
        op.execute(f"ALTER TYPE leadstatus ADD VALUE IF NOT EXISTS '{v}'")
    # --- new engagement/payment event types ---
    for v in ("MEETING_ATTENDED", "MEETING_NO_SHOW", "DEAL_CLOSED", "PAYMENT_RECEIVED"):
        op.execute(f"ALTER TYPE eventtype ADD VALUE IF NOT EXISTS '{v}'")

    op.add_column("tenants", sa.Column("onboarded_at", sa.DateTime(timezone=True)))

    op.create_table(
        "meetings",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lead_id", pg.UUID(as_uuid=True),
                  sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False, server_default="calendly"),
        sa.Column("external_event_uri", sa.String(512)),
        sa.Column("invitee_email", sa.String(320)),
        sa.Column("scheduled_start", sa.DateTime(timezone=True)),
        sa.Column("scheduled_end", sa.DateTime(timezone=True)),
        sa.Column("meeting_url", sa.String(1024)),
        sa.Column("status", sa.String(24), nullable=False, server_default="booked"),
        sa.Column("meta", pg.JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_meetings_tenant", "meetings", ["tenant_id"])
    op.create_index("ix_meetings_lead", "meetings", ["lead_id"])
    op.create_index("ix_meetings_uri", "meetings", ["external_event_uri"])
    op.create_index("ix_meetings_status", "meetings", ["status"])

    op.create_table(
        "payments",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", pg.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True),
        sa.Column("stripe_object_id", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(8), server_default="usd"),
        sa.Column("status", sa.String(32), server_default="paid"),
        sa.Column("meta", pg.JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_payments_tenant", "payments", ["tenant_id"])
    op.create_index("ix_payments_object", "payments", ["stripe_object_id"])

    _rls("meetings")
    # payments.tenant_id is nullable (platform-level events) — same policy works:
    # NULL tenant rows are visible only to unscoped (worker/admin) sessions.
    _rls("payments")


def downgrade() -> None:
    op.drop_table("payments")
    op.drop_table("meetings")
    op.drop_column("tenants", "onboarded_at")
    # Postgres can't remove enum values — harmless to leave.
