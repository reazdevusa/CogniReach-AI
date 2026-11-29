"""Prospect Scout — discovery_runs + discovered_prospects, new agent label.

Revision ID: 0008_prospect_scout
Revises: 0007_email_verified
Create Date: 2026-10-02

The Prospect Scout discovers people who need the tenant's product: agents
search licensed providers for ICP-fit candidates, scan each company for live
need signals (hiring outbound reps, manual outbound, growth events, missing
automation), score need/fit, and let humans shortlist → draft → send
personalized invitation letters through the normal dispatch machinery.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008_prospect_scout"
down_revision = "0007_email_verified"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Enum columns persist member NAMES — PROSPECT_SCOUT for the new agent.
    op.execute("ALTER TYPE agentname ADD VALUE IF NOT EXISTS 'PROSPECT_SCOUT'")

    prospect_status = postgresql.ENUM(
        "DISCOVERED", "SHORTLISTED", "INVITE_DRAFTED", "INVITED", "DECLINED",
        name="prospectstatus", create_type=True,
    )

    op.create_table(
        "discovery_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("name", sa.String(255), nullable=False, server_default="Prospect discovery"),
        sa.Column("query_json", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("provider", sa.String(40)),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("found", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("scored", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("shortlisted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text()),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_discovery_runs_tenant", "discovery_runs", ["tenant_id"])
    op.create_index("ix_discovery_runs_status", "discovery_runs", ["status"])

    op.create_table(
        "discovered_prospects",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("discovery_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("first_name", sa.String(120)),
        sa.Column("last_name", sa.String(120)),
        sa.Column("corporate_email", sa.String(320)),
        sa.Column("linkedin_url", sa.String(512)),
        sa.Column("title", sa.String(255)),
        sa.Column("company_name", sa.String(255)),
        sa.Column("company_domain", sa.String(255)),
        sa.Column("need_score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fit_score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("need_signals", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("need_reasoning", sa.Text()),
        sa.Column("source", sa.String(64), nullable=False, server_default="apollo"),
        sa.Column("status", prospect_status, nullable=False, server_default="DISCOVERED"),
        sa.Column("invite_subject", sa.String(512)),
        sa.Column("invite_body", sa.Text()),
        sa.Column("lead_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("leads.id", ondelete="SET NULL")),
        sa.Column("invited_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_prospects_tenant", "discovered_prospects", ["tenant_id"])
    op.create_index("ix_prospects_run", "discovered_prospects", ["run_id"])
    op.create_index("ix_prospects_email", "discovered_prospects", ["corporate_email"])
    op.create_index("ix_prospects_domain", "discovered_prospects", ["company_domain"])
    op.create_index("ix_prospects_lead", "discovered_prospects", ["lead_id"])
    op.create_index("ix_prospects_tenant_status", "discovered_prospects", ["tenant_id", "status"])
    op.create_index("ix_prospects_tenant_score", "discovered_prospects", ["tenant_id", "need_score"])


def downgrade() -> None:
    op.drop_table("discovered_prospects")
    op.drop_table("discovery_runs")
    op.execute("DROP TYPE IF EXISTS prospectstatus")
    # enum labels cannot be removed without recreating the type
