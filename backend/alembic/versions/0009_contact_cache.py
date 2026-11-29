"""Contact hunts persist — contact_caches table + prospect.contact_hunted_at.

Revision ID: 0009_contact_cache
Revises: 0008_prospect_scout
Create Date: 2026-10-03

Domain-level contact hunts (site scan + search-engine email query) are
expensive — up to ~75s per domain. Without persistence every discovery run
and every "Find contact" click repeated the same work. contact_caches stores
the outcome per (tenant, domain) — found emails/LinkedIn profiles, or the
fact that nothing is published — and discovered_prospects.contact_hunted_at
records when a prospect last had a hunt so the UI can show it.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009_contact_cache"
down_revision = "0008_prospect_scout"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "discovered_prospects",
        sa.Column("contact_hunted_at", sa.DateTime(timezone=True)),
    )

    op.create_table(
        "contact_caches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("domain", sa.String(255), nullable=False),
        sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("emails", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("linkedins", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("company_name", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_contact_caches_tenant", "contact_caches", ["tenant_id"])
    op.create_index("ix_contact_caches_tenant_domain", "contact_caches",
                    ["tenant_id", "domain"], unique=True)


def downgrade() -> None:
    op.drop_table("contact_caches")
    op.drop_column("discovered_prospects", "contact_hunted_at")
