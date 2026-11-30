"""Add the current place evaluation and consolidate photo ownership."""

import sqlalchemy as sa
from alembic import op


revision = "0002_place_mvp"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("places", "place_type", new_column_name="category")
    op.add_column("places", sa.Column("city", sa.String(120)))
    op.add_column("places", sa.Column("address", sa.String(500)))
    op.add_column("places", sa.Column("overall_rating", sa.SmallInteger()))
    op.add_column("places", sa.Column("short_review", sa.Text()))
    op.add_column("places", sa.Column("pros", sa.Text()))
    op.add_column("places", sa.Column("cons", sa.Text()))
    op.add_column("places", sa.Column("last_visit_date", sa.Date()))
    for column_name in ("created_at", "updated_at"):
        op.add_column(
            "places",
            sa.Column(column_name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    op.create_check_constraint(
        op.f("ck_places_overall_rating_range"), "places", "overall_rating BETWEEN 1 AND 5"
    )
    op.execute("""
        WITH latest_visits AS (
            SELECT DISTINCT ON (place_id) id, place_id, visited_on
            FROM visits
            ORDER BY place_id, visited_on DESC, id DESC
        )
        UPDATE places AS place
        SET last_visit_date = visit.visited_on,
            overall_rating = rating.score,
            short_review = review.body
        FROM latest_visits AS visit
        LEFT JOIN ratings AS rating ON rating.visit_id = visit.id
        LEFT JOIN reviews AS review ON review.visit_id = visit.id
        WHERE place.id = visit.place_id
    """)

    op.drop_constraint(op.f("ck_photos_one_owner"), "photos", type_="check")
    op.execute("""
        UPDATE photos AS photo
        SET place_id = visit.place_id
        FROM visits AS visit
        WHERE photo.visit_id = visit.id
    """)
    op.alter_column("photos", "place_id", existing_type=sa.Integer(), nullable=False)
    op.alter_column("photos", "storage_key", existing_type=sa.Text(), nullable=True)
    op.add_column("photos", sa.Column("url", sa.Text()))
    op.create_check_constraint(
        op.f("ck_photos_has_reference"), "photos", "url IS NOT NULL OR storage_key IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM places
                WHERE city IS NOT NULL OR address IS NOT NULL
                   OR pros IS NOT NULL OR cons IS NOT NULL OR updated_at <> created_at
            ) OR EXISTS (SELECT 1 FROM photos WHERE url IS NOT NULL) THEN
                RAISE EXCEPTION 'Downgrade would discard place MVP data';
            END IF;
        END
        $$;
    """)
    op.drop_constraint(op.f("ck_photos_has_reference"), "photos", type_="check")
    op.drop_column("photos", "url")
    op.alter_column("photos", "storage_key", existing_type=sa.Text(), nullable=False)
    op.alter_column("photos", "place_id", existing_type=sa.Integer(), nullable=True)
    op.execute("UPDATE photos SET place_id = NULL WHERE visit_id IS NOT NULL")
    op.create_check_constraint(
        op.f("ck_photos_one_owner"), "photos", "(place_id IS NULL) <> (visit_id IS NULL)"
    )
    op.drop_constraint(op.f("ck_places_overall_rating_range"), "places", type_="check")
    for column_name in (
        "updated_at", "created_at", "last_visit_date", "cons", "pros",
        "short_review", "overall_rating", "address", "city",
    ):
        op.drop_column("places", column_name)
    op.alter_column("places", "category", new_column_name="place_type")
