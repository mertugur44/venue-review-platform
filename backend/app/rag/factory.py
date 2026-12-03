import os
from functools import lru_cache
from typing import Literal

from app.rag import local_pipeline, production_pipeline
from app.rag.embeddings import EmbeddingLoader, IndexEmbeddingProvider
from app.rag.providers.llm.interface import GenerationLoader, GenerationSettings


PIPELINES = {"local": local_pipeline, "production": production_pipeline}


def _mode() -> str:
    mode = os.getenv("RAG_MODE", "local").strip()
    if mode not in PIPELINES:
        raise ValueError("RAG_MODE must be local or production")
    return mode


def load_index_embeddings(
    *, allow_download: bool = False, device: Literal["auto", "cpu", "cuda"] = "auto",
) -> IndexEmbeddingProvider:
    return PIPELINES[_mode()].load_embeddings(allow_download=allow_download, device=device)


@lru_cache(maxsize=2)
def _cached_embeddings(mode: str) -> IndexEmbeddingProvider:
    return PIPELINES[mode].load_embeddings()


def _load_embeddings() -> IndexEmbeddingProvider:
    return _cached_embeddings(_mode())


def get_embedding_loader() -> EmbeddingLoader:
    return _load_embeddings


def _load_generation() -> GenerationSettings | None:
    return PIPELINES[_mode()].load_generation()


def get_generation_loader() -> GenerationLoader:
    return _load_generation
