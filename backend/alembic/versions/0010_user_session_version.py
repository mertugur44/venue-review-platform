"""Keep old editor sessions revoked across account reactivation."""

import sqlalchemy as sa
from alembic import op


revision = "0010_user_session_version"
down_revision = "0009_user_accounts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("session_version", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("users", "session_version")
