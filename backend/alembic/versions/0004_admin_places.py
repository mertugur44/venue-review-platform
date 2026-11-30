"""Add place publication status and gallery order."""

import sqlalchemy as sa
from alembic import op


revision = "0004_admin_places"
down_revision = "0003_half_step_rating"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "places", sa.Column("status", sa.String(16), server_default="published", nullable=False)
    )
    op.execute("""
        UPDATE places SET status = 'draft'
        WHERE city IS NULL OR address IS NULL OR overall_rating IS NULL OR last_visit_date IS NULL
    """)
    op.create_check_constraint(
        op.f("ck_places_status_values"), "places", "status IN ('draft', 'published')"
    )
    op.add_column("photos", sa.Column("position", sa.Integer(), server_default="0", nullable=False))


def downgrade() -> None:
    op.execute("LOCK TABLE places, photos IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM places WHERE status = 'draft'
                AND city IS NOT NULL AND address IS NOT NULL
                AND overall_rating IS NOT NULL AND last_visit_date IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'Downgrade would expose unpublished places';
            END IF;
            IF EXISTS (
                SELECT 1
                FROM (
                    SELECT id, lag(id) OVER (PARTITION BY place_id ORDER BY position, id) AS previous_id
                    FROM photos
                ) AS gallery
                WHERE previous_id > id
            ) THEN
                RAISE EXCEPTION 'Downgrade would discard custom photo order';
            END IF;
        END
        $$;
    """)
    op.drop_column("photos", "position")
    op.drop_constraint(op.f("ck_places_status_values"), "places", type_="check")
    op.drop_column("places", "status")
