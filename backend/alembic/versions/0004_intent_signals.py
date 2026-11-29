"""add lead_intelligence.intent_signals

Revision ID: 0004_intent_signals
Revises: 0003_crm_synced_event
Create Date: 2026-09-26
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "0004_intent_signals"
down_revision = "0003_crm_synced_event"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "lead_intelligence",
        sa.Column("intent_signals", pg.JSONB, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("lead_intelligence", "intent_signals")
