"""add crm_synced event type

Revision ID: 0003_crm_synced_event
Revises: 0002_growth
Create Date: 2026-09-26
"""
from alembic import op

revision = "0003_crm_synced_event"
down_revision = "0002_growth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # PG12+ permits ADD VALUE inside a transaction as long as the new value
    # isn't used by the same transaction — the migration only defines it.
    op.execute("ALTER TYPE eventtype ADD VALUE IF NOT EXISTS 'crm_synced'")


def downgrade() -> None:
    # Postgres can't remove enum values — harmless to leave.
    pass
