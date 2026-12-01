"""Track review chunk sources and the text snapshot used for embedding."""

import sqlalchemy as sa
from alembic import op


revision = "0005_rag_foundation"
down_revision = "0004_admin_places"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("review_chunks", "review_id", existing_type=sa.Integer(), nullable=True)
    op.add_column("review_chunks", sa.Column("place_id", sa.Integer(), nullable=True))
    op.add_column("review_chunks", sa.Column("source_field", sa.String(16), nullable=True))
    # Earlier embeddings have no verifiable source snapshot and must be reindexed.
    op.add_column("review_chunks", sa.Column("source_fingerprint", sa.LargeBinary(), nullable=True))
    op.create_foreign_key(
        op.f("fk_review_chunks_place_id_places"),
        "review_chunks", "places", ["place_id"], ["id"], ondelete="CASCADE",
    )
    op.create_unique_constraint(
        op.f("uq_review_chunks_place_id"), "review_chunks", ["place_id", "source_field", "position"],
    )
    op.create_check_constraint(
        op.f("ck_review_chunks_one_source"), "review_chunks",
        "(review_id IS NOT NULL AND place_id IS NULL AND source_field IS NULL) OR "
        "(review_id IS NULL AND place_id IS NOT NULL AND source_field IS NOT NULL "
        "AND source_field = 'short_review')",
    )
    op.create_check_constraint(
        op.f("ck_review_chunks_source_fingerprint_length"), "review_chunks",
        "octet_length(source_fingerprint) = 32",
    )
    op.create_index(
        op.f("ix_review_chunks_embedding_model"), "review_chunks", ["embedding_model"],
    )


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM review_chunks WHERE place_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Downgrade would discard place review chunks';
            END IF;
        END
        $$;
    """)
    op.drop_index(op.f("ix_review_chunks_embedding_model"), table_name="review_chunks")
    op.drop_constraint(
        op.f("ck_review_chunks_source_fingerprint_length"), "review_chunks", type_="check",
    )
    op.drop_constraint(op.f("ck_review_chunks_one_source"), "review_chunks", type_="check")
    op.drop_constraint(op.f("uq_review_chunks_place_id"), "review_chunks", type_="unique")
    op.drop_constraint(op.f("fk_review_chunks_place_id_places"), "review_chunks", type_="foreignkey")
    op.drop_column("review_chunks", "source_field")
    op.drop_column("review_chunks", "source_fingerprint")
    op.drop_column("review_chunks", "place_id")
    op.alter_column("review_chunks", "review_id", existing_type=sa.Integer(), nullable=False)
