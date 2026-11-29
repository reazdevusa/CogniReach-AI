"""Backfill enum labels added with values instead of member names in 0005.

Revision ID: 0006_enum_name_labels
Revises: 0005_meetings_payments
Create Date: 2026-09-26

SQLAlchemy Enum columns persist member NAMES (NEW, CONTACTED, ...). 0005 added
lowercase value labels to databases that ran it before the correction; this
adds the correct uppercase labels. The stray lowercase labels are inert — PG
cannot drop enum values without recreating the type.
"""
from alembic import op

revision = "0006_enum_name_labels"
down_revision = "0005_meetings_payments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for v in ("MEETING_BOOKED", "MEETING_ATTENDED", "DEAL_CLOSED", "NO_SHOW"):
        op.execute(f"ALTER TYPE leadstatus ADD VALUE IF NOT EXISTS '{v}'")
    for v in ("MEETING_ATTENDED", "MEETING_NO_SHOW", "DEAL_CLOSED",
              "PAYMENT_RECEIVED"):
        op.execute(f"ALTER TYPE eventtype ADD VALUE IF NOT EXISTS '{v}'")


def downgrade() -> None:
    # enum labels cannot be removed without recreating the type
    pass
