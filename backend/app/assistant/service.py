import logging
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import lru_cache
from math import fsum
from threading import BoundedSemaphore
from time import perf_counter

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.assistant.context import SearchContext, resolve_context
from app.assistant.generation import GenerationLoader, generate_plan, render_answer
from app.assistant.schemas import (
    MAX_SNIPPET_LENGTH, MAX_SOURCES, ChatRequest, ChatResult, NoEvidence, Retrieved, SourceCard,
)
from app.models import Photo, Place
from app.photo_storage import is_managed, managed_photo_url
from app.place_queries import place_filter_conditions, public_fields
from app.places import public_router
from app.rag.embeddings import EmbeddingProvider, normalize_embedding
from app.rag.local_embeddings import LocalEmbeddingProvider
from app.rag.repository import (
    PlaceEvidence, live_place_sources, metadata_place_sources, revalidate_place_sources, search_chunks,
)
from app.rag.service import semantic_search
from app.schemas import PhotoUrl


logger = logging.getLogger(__name__)
EmbeddingLoader = Callable[[], EmbeddingProvider]
inference_slot = BoundedSemaphore(1)
photo_url = TypeAdapter(PhotoUrl)
DEFAULT_MAX_DISTANCE = 0.48
MIN_DISTANCE_GAP = 0.035
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
AFFORDABLE_NOTE = re.compile(r"(?:fiyat(?:ı|ları)?\s+(?:uygun(?:du)?|makul(?:dü)?)|ucuz(?:du)?|hesaplı(?:ydı)?)[.!]?")
CARD_SOURCE_TYPES = {"short_review": "short_review", "body": "historical_review", "metadata": "venue_metadata"}


class AssistantUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=1)
def load_local_provider() -> EmbeddingProvider:
    return LocalEmbeddingProvider.load()


def get_embedding_loader() -> EmbeddingLoader:
    return load_local_provider


def _has_candidates(db: Session, context: SearchContext) -> bool:
    candidates = select(Place.id).where(*public_fields, *place_filter_conditions(**context.scope))
    return bool(db.scalar(select(candidates.exists())))


def _cover_photos(db: Session, place_ids: list[int]) -> dict[int, str]:
    photos = db.scalars(
        select(Photo).join(Place).where(Photo.place_id.in_(place_ids), *public_fields)
        .order_by(Photo.place_id, Photo.position, Photo.id)
    )
    covers = {}
    for photo in photos:
        if photo.place_id in covers:
            continue
        if is_managed(photo.storage_key):
            url = managed_photo_url(public_router.prefix, photo.place_id, photo.id)
        else:
            try:
                url = str(photo_url.validate_python(photo.url))
            except ValidationError:
                continue
        covers[photo.place_id] = url
    return covers


def _reason_excerpt(db: Session, provider: EmbeddingProvider, question: str, evidence: PlaceEvidence) -> PlaceEvidence:
    try:
        query = normalize_embedding(provider.embed_query(question))
        chunks = search_chunks(
            db, query, model_id=provider.model_id, place_ids=[evidence.place_id], limit=None,
            max_content_length=MAX_SNIPPET_LENGTH,
        )
        if not chunks:
            return evidence
        excerpts = [(chunk, sentence) for chunk in chunks for sentence in SENTENCE_BREAK.split(chunk.content) if sentence]
        vectors = provider.embed_documents([sentence for _, sentence in excerpts])
        ranked = zip(excerpts, vectors, strict=True)
        (chunk, sentence), _ = max(
            ranked, key=lambda row: fsum(a * b for a, b in zip(query, normalize_embedding(row[1]), strict=True)),
        )
        return replace(chunk, content=sentence)
    except SQLAlchemyError:
        raise
    except Exception as exc:
        logger.warning("Assistant reason excerpt selection failed kind=%s", type(exc).__name__)
        return evidence


def _has_affordable_note(content: str) -> bool:
    return any(AFFORDABLE_NOTE.fullmatch(sentence.strip().lower()) for sentence in SENTENCE_BREAK.split(content))


def _semantic_evidence(db: Session, loader: EmbeddingLoader, context: SearchContext):
    if not inference_slot.acquire(blocking=False):
        raise AssistantUnavailable("inference_busy")
    start = perf_counter()
    try:
        try:
            provider = loader()
            cutoff = float(os.getenv("RAG_ASSISTANT_MAX_DISTANCE", str(DEFAULT_MAX_DISTANCE)))
            if not 0 <= cutoff < 1:
                raise ValueError("The assistant distance cutoff must be in [0, 1)")
        except Exception as exc:
            raise AssistantUnavailable("embedding_setup") from exc
        try:
            hits = semantic_search(
                db, provider, context.query, **context.scope, limit=2,
                distinct_places=True, max_content_length=MAX_SNIPPET_LENGTH,
            )
        except Exception as exc:
            raise AssistantUnavailable("semantic_retrieval") from exc
        logger.info("Assistant semantic search model=%s candidates=%d ms=%.1f",
                    provider.model_id, len(hits), (perf_counter() - start) * 1000)
        if not hits or hits[0].cosine_distance > cutoff:
            return []
        # Check the runner-up even when it falls just outside the absolute cutoff.
        if len(hits) == 2 and hits[1].cosine_distance - hits[0].cosine_distance < MIN_DISTANCE_GAP:
            return []
        best = hits[0]
        if context.affordability and not _has_affordable_note(best.content):
            return []
        if context.original_question and not context.affordability:
            best = _reason_excerpt(db, provider, context.original_question, best)
        return [best]
    finally:
        inference_slot.release()


def _no_matching(context: SearchContext) -> NoEvidence:
    return NoEvidence(
        status="no_matching_venue", answer="Bu filtrelerle eşleşen bir mekan bulamadım.",
        applied_filters=context.applied_filters,
    )


def _source_cards(db: Session, evidence: Sequence[PlaceEvidence]) -> list[SourceCard]:
    covers = _cover_photos(db, [item.place_id for item in evidence])
    return [
        SourceCard(
            venue_id=item.place_id, name=item.place_name, url=item.place_url, rating=float(item.rating),
            district=item.district, category=item.category, cover_photo_url=covers.get(item.place_id),
            source_type=CARD_SOURCE_TYPES[item.source_field], snippet=item.content,
        )
        for item in evidence
    ]


def _metadata_reply(db: Session, context: SearchContext) -> Retrieved | None:
    if context.affordability or not any((context.category, context.district, context.min_rating)):
        return None
    matches = metadata_place_sources(db, **context.scope, limit=1 if context.query else MAX_SOURCES)
    if not matches:
        return None
    answer = "Şu yere bir göz atabilirsin 👇" if len(matches) == 1 else "Şu yerlere bir göz atabilirsin 👇"
    if context.query:
        verified = f"{matches[0].category} kategorisinden bir yer önerebilirim." if context.category else (
            "Filtrelerine uyan bir yer var."
        )
        answer = f"{verified} Aradığın diğer özellikleri doğrulayamadım."
    return Retrieved(status="retrieval_only", answer=answer,
                     applied_filters=context.applied_filters, sources=_source_cards(db, matches))


def respond(
    db: Session, request: ChatRequest, loader: EmbeddingLoader, generation_loader: GenerationLoader,
) -> ChatResult:
    context = resolve_context(db, request)
    if context.clarification:
        return NoEvidence(status="insufficient_evidence", answer=context.clarification, applied_filters=[])
    if not _has_candidates(db, context):
        return _no_matching(context)
    if context.query:
        # Release the catalogue read transaction before loading a model or running inference.
        db.rollback()
        evidence = _semantic_evidence(db, loader, context)
    else:
        evidence = live_place_sources(
            db, **context.scope, limit=MAX_SOURCES, max_content_length=MAX_SNIPPET_LENGTH,
        )
    plan = None
    if evidence:
        try:
            settings = generation_loader()
        except Exception as exc:
            logger.warning("Assistant generation unavailable kind=%s", type(exc).__name__)
            settings = None
        if settings is not None:
            # Do not hold the retrieval transaction open during generation.
            db.rollback()
            plan = generate_plan(settings, request.message, evidence)
            evidence = revalidate_place_sources(db, evidence, district=context.district, category=context.category,
                                                min_rating=context.min_rating)
    if not evidence:
        if not _has_candidates(db, context):
            return _no_matching(context)
        metadata = _metadata_reply(db, context)
        if metadata is not None:
            return metadata
        return NoEvidence(
            status="insufficient_evidence",
            answer="Uygun fiyatı doğrulayacak yeterli bilgim yok." if context.affordability else (
                "Sorun için yeterli değerlendirme bulamadım."
            ),
            applied_filters=context.applied_filters,
        )
    answer = None
    if plan is not None:
        selected = [item for item in evidence if item.place_id in plan.venue_ids]
        if len(selected) == len(plan.venue_ids):
            answer = render_answer(plan, selected, wants_reason=context.wants_reason)
            if answer is not None:
                evidence = selected
    return Retrieved(
        status="success" if answer else "retrieval_only",
        answer=answer or (
            "Şu yere bir göz atabilirsin 👇" if len(evidence) == 1 else "Şu yerlere bir göz atabilirsin 👇"
        ),
        applied_filters=context.applied_filters,
        sources=_source_cards(db, evidence),
    )
