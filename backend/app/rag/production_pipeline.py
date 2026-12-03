import os
from typing import Literal

from app.rag.providers.embeddings.hosted import HostedEmbeddingProvider
from app.rag.providers.http import JsonEndpoint, timeout_seconds
from app.rag.providers.llm.hosted import HostedLLMProvider
from app.rag.providers.llm.interface import GenerationSettings


def load_embeddings(
    *, allow_download: bool = False, device: Literal["auto", "cpu", "cuda"] = "auto",
) -> HostedEmbeddingProvider:
    if allow_download or device != "auto":
        raise ValueError("--download and --device apply only to local embeddings")
    timeout = timeout_seconds(os.getenv("RAG_HOSTED_EMBEDDING_TIMEOUT_SECONDS") or "10")
    endpoint = JsonEndpoint.hosted(
        os.getenv("RAG_HOSTED_EMBEDDING_BASE_URL", "").strip(), timeout,
        os.getenv("RAG_HOSTED_EMBEDDING_API_KEY", "").strip(),
    )
    dimensions = os.getenv("RAG_HOSTED_EMBEDDING_DIMENSIONS", "").strip()
    if not dimensions.isascii() or not dimensions.isdecimal() or len(dimensions) > 5:
        raise ValueError("RAG_HOSTED_EMBEDDING_DIMENSIONS must specify the model's output size")
    return HostedEmbeddingProvider(
        endpoint, os.getenv("RAG_HOSTED_EMBEDDING_MODEL", "").strip(), int(dimensions),
        revision=os.getenv("RAG_HOSTED_EMBEDDING_REVISION", "").strip(),
        query_prefix=os.getenv("RAG_HOSTED_EMBEDDING_QUERY_PREFIX", ""),
        document_prefix=os.getenv("RAG_HOSTED_EMBEDDING_DOCUMENT_PREFIX", ""),
        max_input_bytes=int(os.getenv("RAG_HOSTED_EMBEDDING_MAX_INPUT_BYTES") or "8192"),
    )


def load_generation() -> GenerationSettings | None:
    url = os.getenv("RAG_HOSTED_LLM_BASE_URL", "").strip()
    if not url:
        return None
    timeout = timeout_seconds(os.getenv("RAG_HOSTED_LLM_TIMEOUT_SECONDS") or "8")
    endpoint = JsonEndpoint.hosted(url, timeout, os.getenv("RAG_HOSTED_LLM_API_KEY", "").strip())
    model = os.getenv("RAG_HOSTED_LLM_MODEL", "").strip()
    response_format = os.getenv("RAG_HOSTED_LLM_RESPONSE_FORMAT") or "json_object"
    if not model or response_format not in ("json_object", "json_schema"):
        raise ValueError("Hosted LLM requires a model and a supported response format")
    reasoning_effort = os.getenv("RAG_HOSTED_LLM_REASONING_EFFORT", "").strip() or "low"
    max_completion_tokens = int(os.getenv("RAG_HOSTED_LLM_MAX_COMPLETION_TOKENS") or "256")
    if max_completion_tokens < 1:
        raise ValueError("RAG_HOSTED_LLM_MAX_COMPLETION_TOKENS must be positive")
    provider = HostedLLMProvider(
        endpoint, model, response_format, reasoning_effort=reasoning_effort,
        max_completion_tokens=max_completion_tokens,
    )
    return GenerationSettings(provider, timeout)
