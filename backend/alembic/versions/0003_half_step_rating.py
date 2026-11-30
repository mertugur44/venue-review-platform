"""Allow half-step overall place ratings."""

import sqlalchemy as sa
from alembic import op


revision = "0003_half_step_rating"
down_revision = "0002_place_mvp"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("places", "overall_rating", existing_type=sa.SmallInteger(), type_=sa.Numeric())
    op.create_check_constraint(
        op.f("ck_places_overall_rating_step"), "places", "mod(overall_rating, 0.5) = 0"
    )


def downgrade() -> None:
    op.execute("LOCK TABLE places IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM places WHERE mod(overall_rating, 1) <> 0) THEN
                RAISE EXCEPTION 'Downgrade would discard fractional overall ratings';
            END IF;
        END
        $$;
    """)
    op.drop_constraint(op.f("ck_places_overall_rating_step"), "places", type_="check")
    op.alter_column("places", "overall_rating", existing_type=sa.Numeric(), type_=sa.SmallInteger())
