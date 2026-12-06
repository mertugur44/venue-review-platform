"""Preserve visit-date precision and store optional photo focal points."""

import sqlalchemy as sa
from alembic import op


revision = "0007_venue_display_controls"
down_revision = "0006_venue_score_dimensions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("LOCK TABLE places IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM places
                WHERE last_visit_date NOT BETWEEN DATE '0001-01-01' AND DATE '9999-12-31'
            ) THEN
                RAISE EXCEPTION 'Existing visit date outside supported year range';
            END IF;
        END
        $$;
    """)
    op.alter_column(
        "places", "last_visit_date", existing_type=sa.Date(), type_=sa.String(10),
        postgresql_using="to_char(last_visit_date, 'YYYY-MM-DD')",
    )
    op.create_check_constraint(op.f("ck_places_visit_date_precision"), "places", """
            CASE WHEN last_visit_date IS NULL THEN true
            WHEN left(last_visit_date, 4) = '0000'
                 OR last_visit_date !~ '^[0-9]{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12][0-9]|3[01]))?)?$'
               THEN false
            WHEN length(last_visit_date) = 10
               THEN to_char(last_visit_date::date, 'YYYY-MM-DD') = last_visit_date
            ELSE true END
    """)
    op.add_column("photos", sa.Column("focal_x", sa.SmallInteger(), nullable=True))
    op.add_column("photos", sa.Column("focal_y", sa.SmallInteger(), nullable=True))
    op.create_check_constraint(op.f("ck_photos_focal_point"), "photos", """
            (focal_x IS NULL AND focal_y IS NULL) OR
            (focal_x IS NOT NULL AND focal_y IS NOT NULL
             AND focal_x BETWEEN 0 AND 100 AND focal_y BETWEEN 0 AND 100)
    """)


def downgrade() -> None:
    op.execute("LOCK TABLE places, photos IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM places WHERE length(last_visit_date) < 10) THEN
                RAISE EXCEPTION 'Downgrade would discard visit date precision';
            END IF;
            IF EXISTS (SELECT 1 FROM photos WHERE focal_x IS NOT NULL) THEN
                RAISE EXCEPTION 'Downgrade would discard photo framing';
            END IF;
        END
        $$;
    """)
    op.drop_constraint(op.f("ck_photos_focal_point"), "photos", type_="check")
    op.drop_column("photos", "focal_y")
    op.drop_column("photos", "focal_x")
    op.drop_constraint(op.f("ck_places_visit_date_precision"), "places", type_="check")
    op.alter_column(
        "places", "last_visit_date", existing_type=sa.String(10), type_=sa.Date(),
        postgresql_using="last_visit_date::date",
    )
