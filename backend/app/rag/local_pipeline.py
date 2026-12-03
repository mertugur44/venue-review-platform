import os
from typing import Literal

from app.rag.providers.embeddings.local import LocalModernBERTEmbeddingProvider
from app.rag.providers.http import timeout_seconds
from app.rag.providers.llm.interface import GenerationSettings
from app.rag.providers.llm.local import LocalQwenLLMProvider


def load_embeddings(
    *, allow_download: bool = False, device: Literal["auto", "cpu", "cuda"] = "auto",
) -> LocalModernBERTEmbeddingProvider:
    return LocalModernBERTEmbeddingProvider.load(allow_download=allow_download, device=device)


def load_generation() -> GenerationSettings | None:
    url = os.getenv("RAG_LLM_URL", "").strip()
    if not url:
        return None
    timeout = timeout_seconds(os.getenv("RAG_LLM_TIMEOUT_SECONDS", "8"))
    model = os.getenv("RAG_LLM_MODEL", "venue-assistant").strip()
    return GenerationSettings(LocalQwenLLMProvider.from_url(url, model, timeout), timeout)
