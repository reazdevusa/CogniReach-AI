"""Directory harvesting — contact_caches.directory column.

Revision ID: 0010_directory_cache
Revises: 0009_contact_cache
Create Date: 2026-10-03

When a scanned site turns out to be a directory / job board (a page
linking out to many distinct company domains), the domains it lists are
company leads themselves. Persist them alongside the contact hunt so the
harvest is reused across runs instead of re-derived.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010_directory_cache"
down_revision = "0009_contact_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "contact_caches",
        sa.Column("directory", postgresql.JSONB(), nullable=False,
                  server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("contact_caches", "directory")
