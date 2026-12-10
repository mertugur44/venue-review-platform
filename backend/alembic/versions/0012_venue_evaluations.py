"""Separate physical venues from existing evaluations, retaining evaluation IDs."""

import sqlalchemy as sa
from alembic import op


revision = "0012_venue_evaluations"
down_revision = "0011_place_review_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "venues",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("city", sa.String(120)),
        sa.Column("district", sa.String(120), nullable=False),
        sa.Column("address", sa.String(500)),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.add_column("places", sa.Column("venue_id", sa.Integer()))
    op.add_column("places", sa.Column("reviewer_id", sa.Integer()))
    op.add_column("places", sa.Column("legacy_unattributed", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("""
        INSERT INTO venues (id, name, city, district, address, category, created_at, updated_at)
        SELECT id, name, city, district, address, category, created_at, updated_at FROM places
    """)
    op.execute("""
        SELECT setval(pg_get_serial_sequence('venues', 'id'), GREATEST(COALESCE(max(id), 0), 1), max(id) >= 1)
        FROM venues HAVING count(*) > 0
    """)
    op.execute("""
        UPDATE places
        SET venue_id = id, reviewer_id = created_by,
            legacy_unattributed = created_by IS NULL AND NOT requires_review
    """)
    op.create_foreign_key(op.f("fk_places_venue_id_venues"), "places", "venues", ["venue_id"], ["id"])
    op.create_foreign_key(op.f("fk_places_reviewer_id_users"), "places", "users", ["reviewer_id"], ["id"])
    op.create_unique_constraint("uq_places_venue_reviewer", "places", ["venue_id", "reviewer_id"])


def downgrade() -> None:
    op.execute("LOCK TABLE places, venues IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM places WHERE venue_id IS NOT NULL
                GROUP BY venue_id HAVING count(*) > 1
            ) OR EXISTS (
                SELECT 1 FROM places WHERE reviewer_id IS DISTINCT FROM created_by
            ) THEN
                RAISE EXCEPTION 'Downgrade would discard venue grouping or reviewer attribution';
            END IF;
        END
        $$;
    """)
    op.drop_constraint("uq_places_venue_reviewer", "places", type_="unique")
    op.drop_constraint(op.f("fk_places_reviewer_id_users"), "places", type_="foreignkey")
    op.drop_constraint(op.f("fk_places_venue_id_venues"), "places", type_="foreignkey")
    for name in ("legacy_unattributed", "reviewer_id", "venue_id"):
        op.drop_column("places", name)
    op.drop_table("venues")
