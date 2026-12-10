"""Add venue ownership and moderation without guessing legacy owners."""

import sqlalchemy as sa
from alembic import op


revision = "0011_place_review_workflow"
down_revision = "0010_user_session_version"
branch_labels = None
depends_on = None

ACTOR_COLUMNS = ("created_by", "updated_by", "submitted_by", "approved_by")
TIME_COLUMNS = ("submitted_at", "approved_at")


def upgrade() -> None:
    for name in ACTOR_COLUMNS:
        op.add_column("places", sa.Column(name, sa.Integer()))
        op.create_foreign_key(op.f(f"fk_places_{name}_users"), "places", "users", [name], ["id"])
    for name in TIME_COLUMNS:
        op.add_column("places", sa.Column(name, sa.DateTime(timezone=True)))
    op.add_column("places", sa.Column("requires_review", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index(op.f("ix_places_created_by"), "places", ["created_by"])
    op.drop_constraint(op.f("ck_places_status_values"), "places", type_="check")
    op.create_check_constraint(
        op.f("ck_places_status_values"), "places", "status IN ('draft', 'pending_review', 'published')",
    )


def downgrade() -> None:
    op.execute("LOCK TABLE places IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM places
                WHERE status = 'pending_review' OR requires_review OR
                    num_nonnulls(created_by, updated_by, submitted_by, approved_by, submitted_at, approved_at) > 0
            ) THEN
                RAISE EXCEPTION 'Downgrade would discard venue workflow data';
            END IF;
        END
        $$;
    """)
    op.drop_constraint(op.f("ck_places_status_values"), "places", type_="check")
    op.create_check_constraint(op.f("ck_places_status_values"), "places", "status IN ('draft', 'published')")
    op.drop_index(op.f("ix_places_created_by"), table_name="places")
    for name in ACTOR_COLUMNS:
        op.drop_constraint(op.f(f"fk_places_{name}_users"), "places", type_="foreignkey")
    for name in (*ACTOR_COLUMNS, *TIME_COLUMNS, "requires_review"):
        op.drop_column("places", name)
