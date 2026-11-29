"""Universal engine — external_projects, target_matches, booked_meetings,
plus intent_prompts.project_id link.

Revision ID: 0014_universal_engine
Revises: 0013_intent_orchestrator
Create Date: 2026-10-04

All four tables are tenant-private (RLS as in 0001). project_embedding is
JSONB — same pgvector-upgradeable approach as 0012/0013.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014_universal_engine"
down_revision = "0013_intent_orchestrator"
branch_labels = None
depends_on = None

_TENANT_RLS = """
    CREATE POLICY tenant_isolation_{t} ON {t}
    USING (
        NULLIF(current_setting('app.tenant_id', true), '') IS NULL
        OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
    )
    WITH CHECK (
        NULLIF(current_setting('app.tenant_id', true), '') IS NULL
        OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
    )
"""


def upgrade() -> None:
    op.create_table(
        "external_projects",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("source_app_id", sa.String(100)),
        sa.Column("project_name", sa.String(255)),
        sa.Column("project_url", sa.Text),
        sa.Column("raw_description", sa.Text),
        sa.Column("extracted_icp", postgresql.JSONB(), server_default="{}"),
        sa.Column("project_embedding", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
    )
    op.create_index("ix_external_projects_tenant",
                    "external_projects", ["tenant_id"])

    op.add_column("intent_prompts", sa.Column(
        "project_id", postgresql.UUID(as_uuid=True),
        sa.ForeignKey("external_projects.id", ondelete="SET NULL")))
    op.create_index("ix_intent_prompts_project",
                    "intent_prompts", ["project_id"])

    op.create_table(
        "target_matches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("prompt_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("intent_prompts.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_name", sa.String(255)),
        sa.Column("entity_email", sa.String(320)),
        sa.Column("entity_domain", sa.String(255)),
        sa.Column("entity_data", postgresql.JSONB(), server_default="{}"),
        sa.Column("match_score", sa.Float, nullable=False,
                  server_default="0"),
        sa.Column("reasoning", sa.Text),
        sa.Column("pitch_text", sa.Text),
        sa.Column("outreach_status", sa.String(50), nullable=False,
                  server_default="pending"),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
    )
    op.create_index("ix_target_matches_prompt", "target_matches", ["prompt_id"])
    op.create_index("ix_target_matches_tenant", "target_matches", ["tenant_id"])
    op.create_index("ix_target_matches_email", "target_matches", ["entity_email"])
    op.create_index("ix_target_matches_status", "target_matches",
                    ["outreach_status"])

    op.create_table(
        "booked_meetings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("target_match_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("target_matches.id", ondelete="SET NULL")),
        sa.Column("prospect_email", sa.String(320)),
        sa.Column("meeting_time", sa.DateTime(timezone=True)),
        sa.Column("calendar_event_id", sa.Text),
        sa.Column("meeting_url", sa.String(1024)),
        sa.Column("provider", sa.String(40), nullable=False,
                  server_default="google_calendar"),
        sa.Column("meeting_status", sa.String(50), nullable=False,
                  server_default="confirmed"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
    )
    op.create_index("ix_booked_meetings_tenant", "booked_meetings",
                    ["tenant_id"])
    op.create_index("ix_booked_meetings_target", "booked_meetings",
                    ["target_match_id"])

    for t in ("external_projects", "target_matches", "booked_meetings"):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(_TENANT_RLS.format(t=t))


def downgrade() -> None:
    for t in ("booked_meetings", "target_matches", "external_projects"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{t} ON {t}")
        op.drop_table(t)
    op.drop_index("ix_intent_prompts_project", table_name="intent_prompts")
    op.drop_column("intent_prompts", "project_id")
