"""Intent orchestrator — intent_prompts + intent_match_results.

Revision ID: 0013_intent_orchestrator
Revises: 0012_marketplace_growth
Create Date: 2026-10-04

Both tables are tenant-private (RLS like 0001). prompt_embedding is JSONB —
same upgradeable-to-pgvector approach as migration 0012.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013_intent_orchestrator"
down_revision = "0012_marketplace_growth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "intent_prompts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("raw_prompt", sa.Text, nullable=False),
        sa.Column("classified_intent", sa.String(50)),
        sa.Column("extracted_parameters", postgresql.JSONB(),
                  server_default="{}"),
        sa.Column("prompt_embedding", postgresql.JSONB()),
        sa.Column("status", sa.String(20), nullable=False,
                  server_default="processing"),
        sa.Column("progress_events", postgresql.JSONB(),
                  server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
    )
    op.create_index("ix_intent_prompts_tenant", "intent_prompts", ["tenant_id"])
    op.create_index("ix_intent_prompts_status", "intent_prompts", ["status"])
    op.create_index("ix_intent_prompts_tenant_created",
                    "intent_prompts", ["tenant_id", "created_at"])

    op.create_table(
        "intent_match_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("prompt_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("intent_prompts.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("matched_entity_type", sa.String(50), nullable=False),
        sa.Column("matched_entity_data", postgresql.JSONB(),
                  server_default="{}"),
        sa.Column("match_score", sa.Float, nullable=False,
                  server_default="0"),
        sa.Column("match_reasoning", sa.Text),
        sa.Column("recommended_action", sa.String(50)),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
    )
    op.create_index("ix_intent_match_prompt", "intent_match_results",
                    ["prompt_id"])
    op.create_index("ix_intent_match_tenant", "intent_match_results",
                    ["tenant_id"])
    op.create_index("ix_intent_match_prompt_score",
                    "intent_match_results", ["prompt_id", "match_score"])

    for table in ("intent_prompts", "intent_match_results"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""
            CREATE POLICY tenant_isolation_{table} ON {table}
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
    for t in ("intent_match_results", "intent_prompts"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{t} ON {t}")
        op.drop_table(t)
