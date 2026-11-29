"""Phone capture — contact_caches.phones + discovered_prospects.phone.

Revision ID: 0011_prospect_phone
Revises: 0010_directory_cache
Create Date: 2026-10-03

The site scan now also collects published phone/mobile numbers (tel:
links and visible text). They persist on the per-domain contact cache
and land on the prospect so the UI shows every channel the company
actually published.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011_prospect_phone"
down_revision = "0010_directory_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "contact_caches",
        sa.Column("phones", postgresql.JSONB(), nullable=False,
                  server_default="[]"),
    )
    op.add_column(
        "discovered_prospects",
        sa.Column("phone", sa.String(64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("discovered_prospects", "phone")
    op.drop_column("contact_caches", "phones")
