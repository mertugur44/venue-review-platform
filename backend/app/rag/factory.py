from functools import lru_cache

from app.rag.embeddings import EmbeddingLoader
from app.rag.production_pipeline import load_embeddings, load_generation
from app.rag.providers.llm.interface import GenerationLoader


cached_embeddings = lru_cache(maxsize=1)(load_embeddings)


def get_embedding_loader() -> EmbeddingLoader:
    return cached_embeddings


def get_generation_loader() -> GenerationLoader:
    return load_generation
