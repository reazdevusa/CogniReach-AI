"""B2B marketplace + growth engine tables.

Revision ID: 0012_marketplace_growth
Revises: 0011_prospect_phone
Create Date: 2026-10-04

marketplace_listings / marketplace_deals are cross-tenant by design — the
marketplace matches buyers and sellers across companies — so they carry no
RLS; the service layer enforces write-ownership and `active` read
visibility. growth_recommendations is tenant-private and gets RLS like the
rest. company_intelligence is the shared public-data moat (no tenant).

Embeddings are stored as JSONB float arrays because pgvector is not
installed on every target Postgres; the service layer computes cosine
similarity in application code over bounded candidate sets. To upgrade to
native pgvector later, install the extension and migrate the JSONB column
to vector(1536) — the service interface is identical.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012_marketplace_growth"
down_revision = "0011_prospect_phone"
branch_labels = None
depends_on = None


def upgrade() -> None:
    listing_type = postgresql.ENUM(
        "SELL", "BUY", name="listingtype", create_type=True)
    listing_status = postgresql.ENUM(
        "ACTIVE", "PAUSED", "CLOSED", name="listingstatus", create_type=True)
    deal_status = postgresql.ENUM(
        "INQUIRY", "NEGOTIATING", "CLOSED_WON", "CLOSED_LOST",
        name="dealstatus", create_type=True)
    rec_status = postgresql.ENUM(
        "NEW", "SAVED", "DISMISSED", "CONNECTED", name="recstatus",
        create_type=True)

    op.create_table(
        "marketplace_listings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("listing_type", listing_type, nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("category", sa.String(120)),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("pricing_model", sa.String(120)),
        sa.Column("target_icp", sa.Text),
        sa.Column("embedding", postgresql.JSONB()),
        sa.Column("status", listing_status, nullable=False,
                  server_default="ACTIVE"),
        sa.Column("company_name", sa.String(255)),
        sa.Column("company_domain", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
    )
    op.create_index("ix_marketplace_listings_tenant",
                    "marketplace_listings", ["tenant_id"])
    op.create_index("ix_marketplace_listings_type",
                    "marketplace_listings", ["listing_type"])
    op.create_index("ix_marketplace_listings_status",
                    "marketplace_listings", ["status"])
    op.create_index("ix_marketplace_listings_category",
                    "marketplace_listings", ["category"])
    op.create_index("ix_marketplace_listings_domain",
                    "marketplace_listings", ["company_domain"])
    op.create_index("ix_marketplace_listings_active_type",
                    "marketplace_listings", ["status", "listing_type"])

    op.create_table(
        "marketplace_deals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("listing_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("marketplace_listings.id",
                                ondelete="CASCADE"), nullable=False),
        sa.Column("buyer_tenant_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("seller_tenant_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("buyer_user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("status", deal_status, nullable=False,
                  server_default="INQUIRY"),
        sa.Column("message", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
    )
    op.create_index("ix_marketplace_deals_listing",
                    "marketplace_deals", ["listing_id"])
    op.create_index("ix_marketplace_deals_buyer",
                    "marketplace_deals", ["buyer_tenant_id"])
    op.create_index("ix_marketplace_deals_seller",
                    "marketplace_deals", ["seller_tenant_id"])

    op.create_table(
        "company_intelligence",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("domain", sa.String(255), nullable=False),
        sa.Column("company_name", sa.String(255)),
        sa.Column("industry", sa.String(160)),
        sa.Column("employee_count", sa.Integer),
        sa.Column("tech_stack", postgresql.JSONB(),
                  server_default="[]"),
        sa.Column("scraped_raw_text", sa.Text),
        sa.Column("business_summary", sa.Text),
        sa.Column("summary_embedding", postgresql.JSONB()),
        sa.Column("last_enriched_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
        sa.UniqueConstraint("domain", name="uq_company_intelligence_domain"),
    )
    op.create_index("ix_company_intelligence_domain",
                    "company_intelligence", ["domain"])
    op.create_index("ix_company_intelligence_industry",
                    "company_intelligence", ["industry"])

    op.create_table(
        "growth_recommendations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("target_intel_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("company_intelligence.id",
                                ondelete="SET NULL")),
        sa.Column("listing_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("marketplace_listings.id",
                                ondelete="SET NULL")),
        sa.Column("match_score", sa.Float, nullable=False,
                  server_default="0"),
        sa.Column("match_reason", sa.Text),
        sa.Column("recommended_action", sa.Text),
        sa.Column("suggested_pitch", sa.Text),
        sa.Column("target_name", sa.String(255)),
        sa.Column("target_domain", sa.String(255)),
        sa.Column("status", rec_status, nullable=False,
                  server_default="NEW"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
    )
    op.create_index("ix_growth_recs_tenant",
                    "growth_recommendations", ["tenant_id"])
    op.create_index("ix_growth_recs_status",
                    "growth_recommendations", ["status"])
    op.create_index("ix_growth_recs_tenant_score",
                    "growth_recommendations", ["tenant_id", "match_score"])

    # tenant-private recommendations — same RLS pattern as 0001
    op.execute("ALTER TABLE growth_recommendations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE growth_recommendations FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY tenant_isolation_growth_recommendations
        ON growth_recommendations
        USING (
            NULLIF(current_setting('app.tenant_id', true), '') IS NULL
            OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
        )
        WITH CHECK (
            NULLIF(current_setting('app.tenant_id', true), '') IS NULL
            OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
        )
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation_growth_recommendations "
               "ON growth_recommendations")
    for t in ("growth_recommendations", "company_intelligence",
              "marketplace_deals", "marketplace_listings"):
        op.drop_table(t)
    for e in ("recstatus", "dealstatus", "listingstatus", "listingtype"):
        op.execute(f"DROP TYPE IF EXISTS {e}")
