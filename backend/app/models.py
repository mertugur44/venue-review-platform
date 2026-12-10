from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    LargeBinary,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.venue_scores import SCORE_DIMENSIONS


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


AccountRole = Literal["admin", "editor"]


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "(email IS NULL AND password_hash IS NULL AND role IS NULL AND NOT is_active) OR "
            "(email IS NOT NULL AND password_hash IS NOT NULL AND role IS NOT NULL "
            "AND role IN ('admin', 'editor'))",
            name="account_fields",
        ),
        CheckConstraint(
            "email = lower(email) AND email ~ '^[^@[:space:]]+@[^@[:space:]]+$'",
            name="email_normalized",
        ),
        CheckConstraint("password_hash ~ '^[0-9a-f]{32}:[0-9a-f]{64}$'", name="password_hash_format"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(120), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(97))
    role: Mapped[AccountRole | None] = mapped_column(String(16))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    session_version: Mapped[int] = mapped_column(server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Venue(Base):
    __tablename__ = "venues"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    city: Mapped[str | None] = mapped_column(String(120))
    district: Mapped[str] = mapped_column(String(120))
    address: Mapped[str | None] = mapped_column(String(500))
    category: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.clock_timestamp()
    )


class Place(Base):
    """One evaluation. Keep the original place ID for photos, URLs and indexed evidence."""

    __tablename__ = "places"
    __table_args__ = (
        UniqueConstraint("venue_id", "reviewer_id", name="uq_places_venue_reviewer"),
        CheckConstraint("""
            CASE WHEN last_visit_date IS NULL THEN true
            WHEN left(last_visit_date, 4) = '0000'
                 OR last_visit_date !~ '^[0-9]{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12][0-9]|3[01]))?)?$'
               THEN false
            WHEN length(last_visit_date) = 10
               THEN to_char(last_visit_date::date, 'YYYY-MM-DD') = last_visit_date
            ELSE true END
        """, name="visit_date_precision"),
        CheckConstraint("overall_rating BETWEEN 1 AND 5", name="overall_rating_range"),
        CheckConstraint("mod(overall_rating, 0.5) = 0", name="overall_rating_step"),
        CheckConstraint("status IN ('draft', 'pending_review', 'published')", name="status_values"),
        *(
            CheckConstraint(
                f"{field} BETWEEN 1 AND 5 AND mod({field}, 0.5) = 0", name=f"{field}_valid",
            )
            for field in SCORE_DIMENSIONS
        ),
        CheckConstraint(
            "num_nonnulls(taste_score, price_score, atmosphere_score, location_score) = 0 OR "
            "(num_nonnulls(taste_score, price_score, atmosphere_score, location_score) = 4 "
            "AND overall_rating IS NOT NULL "
            "AND overall_rating = round((taste_score + price_score + atmosphere_score + location_score) / 2) / 2)",
            name="derived_rating",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    city: Mapped[str | None] = mapped_column(String(120))
    district: Mapped[str] = mapped_column(String(120))
    address: Mapped[str | None] = mapped_column(String(500))
    category: Mapped[str] = mapped_column(String(80))
    overall_rating: Mapped[Decimal | None] = mapped_column(Numeric())
    taste_score: Mapped[Decimal | None] = mapped_column(Numeric())
    price_score: Mapped[Decimal | None] = mapped_column(Numeric())
    atmosphere_score: Mapped[Decimal | None] = mapped_column(Numeric())
    location_score: Mapped[Decimal | None] = mapped_column(Numeric())
    short_review: Mapped[str | None] = mapped_column(Text)
    pros: Mapped[str | None] = mapped_column(Text)
    cons: Mapped[str | None] = mapped_column(Text)
    last_visit_date: Mapped[str | None] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(16), server_default=text("'published'"))
    requires_review: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    venue_id: Mapped[int | None] = mapped_column(ForeignKey("venues.id"))
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    legacy_unattributed: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    venue: Mapped[Venue | None] = relationship()
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    submitted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.clock_timestamp()
    )
    photos: Mapped[list["Photo"]] = relationship(
        order_by="(Photo.position, Photo.id)",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    @property
    def rating(self) -> Decimal | None:
        return self.overall_rating


class Visit(Base):
    __tablename__ = "visits"

    id: Mapped[int] = mapped_column(primary_key=True)
    place_id: Mapped[int] = mapped_column(
        ForeignKey("places.id", ondelete="CASCADE"), index=True
    )
    visited_on: Mapped[date] = mapped_column(Date)


class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    visit_id: Mapped[int] = mapped_column(
        ForeignKey("visits.id", ondelete="CASCADE"), unique=True
    )
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    body: Mapped[str] = mapped_column(Text)


class Rating(Base):
    __tablename__ = "ratings"
    __table_args__ = (CheckConstraint("score BETWEEN 1 AND 5", name="score_range"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    visit_id: Mapped[int] = mapped_column(
        ForeignKey("visits.id", ondelete="CASCADE"), unique=True
    )
    score: Mapped[int] = mapped_column(SmallInteger)


class Photo(Base):
    __tablename__ = "photos"
    __table_args__ = (
        CheckConstraint("url IS NOT NULL OR storage_key IS NOT NULL", name="has_reference"),
        CheckConstraint("""
            (focal_x IS NULL AND focal_y IS NULL) OR
            (focal_x IS NOT NULL AND focal_y IS NOT NULL
             AND focal_x BETWEEN 0 AND 100 AND focal_y BETWEEN 0 AND 100)
        """, name="focal_point"),
        CheckConstraint(
            "focal_zoom IS NULL OR (focal_x IS NOT NULL AND focal_zoom BETWEEN 100 AND 200)",
            name="focal_zoom",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    place_id: Mapped[int] = mapped_column(
        ForeignKey("places.id", ondelete="CASCADE"), index=True
    )
    visit_id: Mapped[int | None] = mapped_column(
        ForeignKey("visits.id", ondelete="CASCADE"), index=True
    )
    storage_key: Mapped[str | None] = mapped_column(Text, unique=True)
    url: Mapped[str | None] = mapped_column(Text)
    caption: Mapped[str | None] = mapped_column(Text)
    position: Mapped[int] = mapped_column(server_default=text("0"))
    focal_x: Mapped[int | None] = mapped_column(SmallInteger)
    focal_y: Mapped[int | None] = mapped_column(SmallInteger)
    focal_zoom: Mapped[int | None] = mapped_column(SmallInteger)

    @property
    def focal_point(self) -> dict[str, int] | None:
        if self.focal_x is None or self.focal_y is None:
            return None
        point = {"x": self.focal_x, "y": self.focal_y}
        if self.focal_zoom is not None:
            point["zoom"] = self.focal_zoom
        return point


class ReviewChunk(Base):
    __tablename__ = "review_chunks"
    __table_args__ = (
        UniqueConstraint("review_id", "position"),
        UniqueConstraint("place_id", "source_field", "position"),
        CheckConstraint("position >= 0", name="non_negative_position"),
        CheckConstraint(
            "(review_id IS NOT NULL AND place_id IS NULL AND source_field IS NULL) OR "
            "(review_id IS NULL AND place_id IS NOT NULL AND source_field IS NOT NULL "
            "AND source_field = 'short_review')",
            name="one_source",
        ),
        CheckConstraint(
            "(embedding IS NULL) = (embedding_model IS NULL)", name="embedding_with_model"
        ),
        CheckConstraint("octet_length(source_fingerprint) = 32", name="source_fingerprint_length"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int | None] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"))
    place_id: Mapped[int | None] = mapped_column(ForeignKey("places.id", ondelete="CASCADE"))
    source_field: Mapped[str | None] = mapped_column(String(16))
    position: Mapped[int]
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[Any | None] = mapped_column(VECTOR())
    embedding_model: Mapped[str | None] = mapped_column(Text, index=True)
    source_fingerprint: Mapped[bytes | None] = mapped_column(LargeBinary)


class EmbeddingJob(Base):
    __tablename__ = "embedding_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="status_values",
        ),
        CheckConstraint("attempt_count >= 0", name="non_negative_attempt_count"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    review_chunk_id: Mapped[int] = mapped_column(
        ForeignKey("review_chunks.id", ondelete="CASCADE"), unique=True
    )
    status: Mapped[str] = mapped_column(String(16), server_default=text("'pending'"))
    attempt_count: Mapped[int] = mapped_column(server_default=text("0"))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
