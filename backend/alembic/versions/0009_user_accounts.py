"""Add optional login accounts without changing existing author IDs."""

import sqlalchemy as sa
from alembic import op


revision = "0009_user_accounts"
down_revision = "0008_photo_focal_zoom"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email", sa.String(120)))
    op.add_column("users", sa.Column("password_hash", sa.String(97)))
    op.add_column("users", sa.Column("role", sa.String(16)))
    op.add_column("users", sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column(
        "users",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_unique_constraint(op.f("uq_users_email"), "users", ["email"])
    op.create_check_constraint(
        op.f("ck_users_account_fields"), "users",
        "(email IS NULL AND password_hash IS NULL AND role IS NULL AND NOT is_active) OR "
        "(email IS NOT NULL AND password_hash IS NOT NULL AND role IS NOT NULL "
        "AND role IN ('admin', 'editor'))",
    )
    op.create_check_constraint(
        op.f("ck_users_email_normalized"), "users",
        "email = lower(email) AND email ~ '^[^@[:space:]]+@[^@[:space:]]+$'",
    )
    op.create_check_constraint(
        op.f("ck_users_password_hash_format"), "users", "password_hash ~ '^[0-9a-f]{32}:[0-9a-f]{64}$'",
    )


def downgrade() -> None:
    op.execute("LOCK TABLE users IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM users WHERE email IS NOT NULL) THEN
                RAISE EXCEPTION 'Downgrade would discard user accounts';
            END IF;
        END
        $$;
    """)
    op.drop_constraint(op.f("ck_users_password_hash_format"), "users", type_="check")
    op.drop_constraint(op.f("ck_users_email_normalized"), "users", type_="check")
    op.drop_constraint(op.f("ck_users_account_fields"), "users", type_="check")
    op.drop_constraint(op.f("uq_users_email"), "users", type_="unique")
    for column in ("created_at", "is_active", "role", "password_hash", "email"):
        op.drop_column("users", column)
