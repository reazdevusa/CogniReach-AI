"""users.email_verified — trial credits gated behind email verification.

Revision ID: 0007_email_verified
Revises: 0006_enum_name_labels
Create Date: 2026-09-26

Existing users are backfilled verified=true so current workspaces keep
working; only new signups go through verification.
"""
import sqlalchemy as sa
from alembic import op

revision = "0007_email_verified"
down_revision = "0006_enum_name_labels"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("email_verified", sa.Boolean(), nullable=False,
                  server_default=sa.text("false")),
    )
    op.execute("UPDATE users SET email_verified = true")
    op.alter_column("users", "email_verified", server_default=None)


def downgrade() -> None:
    op.drop_column("users", "email_verified")
