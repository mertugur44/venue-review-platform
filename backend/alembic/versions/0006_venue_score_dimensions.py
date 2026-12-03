"""Add nullable half-step venue scoring dimensions."""

import sqlalchemy as sa
from alembic import op


revision = "0006_venue_score_dimensions"
down_revision = "0005_rag_foundation"
branch_labels = None
depends_on = None

DIMENSIONS = ("taste_score", "price_score", "atmosphere_score", "location_score")


def upgrade() -> None:
    for field in DIMENSIONS:
        op.add_column("places", sa.Column(field, sa.Numeric(), nullable=True))
        op.create_check_constraint(
            op.f(f"ck_places_{field}_valid"),
            "places", f"{field} BETWEEN 1 AND 5 AND mod({field}, 0.5) = 0",
        )
    fields = ", ".join(DIMENSIONS)
    total = " + ".join(DIMENSIONS)
    op.create_check_constraint(
        op.f("ck_places_derived_rating"),
        "places",
        f"num_nonnulls({fields}) = 0 OR "
        f"(num_nonnulls({fields}) = 4 AND overall_rating IS NOT NULL "
        f"AND overall_rating = round(({total}) / 2) / 2)",
    )


def downgrade() -> None:
    op.execute("LOCK TABLE places IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM places WHERE taste_score IS NOT NULL) THEN
                RAISE EXCEPTION 'Downgrade would discard venue scoring dimensions';
            END IF;
        END
        $$;
    """)
    op.drop_constraint(op.f("ck_places_derived_rating"), "places", type_="check")
    for field in reversed(DIMENSIONS):
        op.drop_constraint(op.f(f"ck_places_{field}_valid"), "places", type_="check")
        op.drop_column("places", field)
