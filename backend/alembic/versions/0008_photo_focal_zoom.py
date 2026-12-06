"""Store optional zoom for the venue-card crop."""

import sqlalchemy as sa
from alembic import op


revision = "0008_photo_focal_zoom"
down_revision = "0007_venue_display_controls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("photos", sa.Column("focal_zoom", sa.SmallInteger(), nullable=True))
    op.create_check_constraint(
        op.f("ck_photos_focal_zoom"), "photos",
        "focal_zoom IS NULL OR (focal_x IS NOT NULL AND focal_zoom BETWEEN 100 AND 200)",
    )


def downgrade() -> None:
    op.execute("LOCK TABLE photos IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM photos WHERE focal_zoom > 100) THEN
                RAISE EXCEPTION 'Downgrade would discard photo zoom';
            END IF;
        END
        $$;
    """)
    op.drop_constraint(op.f("ck_photos_focal_zoom"), "photos", type_="check")
    op.drop_column("photos", "focal_zoom")
