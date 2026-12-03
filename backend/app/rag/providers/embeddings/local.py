import json
import os
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path
from typing import Literal

from app.rag.embeddings import normalize_embedding, validate_dimensions


DEFAULT_MODEL = "ytu-ce-cosmos/modernbert-tr-embed"


def _prefix(template: str) -> str:
    # Some model cards store a template, while Sentence Transformers prepends a literal prompt.
    prefix = template.removesuffix("{text}")
    if "{text}" in prefix:
        raise ValueError("Embedding prompts must be prefixes or end with a single {text} placeholder")
    return prefix


class LocalModernBERTEmbeddingProvider:
    """A pinned Sentence Transformers snapshot with separate retrieval prompts."""

    def __init__(self, model, *, repo_id: str, revision: str):
        self._model = model
        self.dimensions = model.get_embedding_dimension()
        validate_dimensions(self.dimensions)
        self.device = str(model.device)
        self._max_length = model.max_seq_length
        if type(self._max_length) is not int or self._max_length < 1:
            raise ValueError("Embedding model must declare a positive input token limit")

        self._query_prompt = _prefix(os.getenv("RAG_EMBEDDING_QUERY_PROMPT", model.prompts.get("query", "")))
        document_prompt = next(
            (model.prompts[key] for key in ("document", "passage", "corpus") if key in model.prompts),
            "",
        )
        self._document_prompt = _prefix(os.getenv("RAG_EMBEDDING_DOCUMENT_PROMPT", document_prompt))
        config = json.dumps([self.dimensions, self._max_length, self._query_prompt, self._document_prompt])
        config_id = sha256(config.encode("utf-8")).hexdigest()[:16]
        self.model_id = f"{repo_id}@{revision}:st:{config_id}"

    @classmethod
    def load(
        cls, *, allow_download: bool = False, device: Literal["auto", "cpu", "cuda"] = "auto",
    ) -> "LocalModernBERTEmbeddingProvider":
        import torch
        from huggingface_hub import snapshot_download
        from sentence_transformers import SentenceTransformer

        repo_id = os.getenv("RAG_EMBEDDING_MODEL", DEFAULT_MODEL).strip()
        if not repo_id:
            raise ValueError("RAG_EMBEDDING_MODEL must be a Hugging Face repository ID")
        snapshot = Path(snapshot_download(
            repo_id,
            revision=os.getenv("RAG_EMBEDDING_REVISION") or None,
            token=False,
            local_files_only=not allow_download,
            allow_patterns=["*.json", "*.safetensors", "*.model", "*.txt", "*.tiktoken", "*.jinja", "*.vocab"],
            ignore_patterns=["onnx/*", "openvino/*"],
        ))
        model = SentenceTransformer(
            str(snapshot), device="cpu", local_files_only=True, trust_remote_code=False,
            model_kwargs={"use_safetensors": True},
        )
        if device == "cuda" or (device == "auto" and torch.cuda.is_available()):
            try:
                model.to("cuda")
            except RuntimeError:
                if device == "cuda":
                    raise
                model.to("cpu")
        return cls(model, repo_id=repo_id, revision=snapshot.name)

    def document_fits(self, text: str) -> bool:
        return self._fits(self._document_prompt + text)

    def embed_query(self, text: str) -> list[float]:
        if not self._fits(self._query_prompt + text):
            raise ValueError("Embedding query exceeds the model input token limit")
        result = self._model.encode_query([text], prompt=self._query_prompt, show_progress_bar=False)
        return self._vector(result[0])

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        if not all(map(self.document_fits, texts)):
            raise ValueError("Embedding document exceeds the model input token limit")
        result = self._model.encode_document(
            list(texts), prompt=self._document_prompt, show_progress_bar=False, batch_size=8,
        )
        return [self._vector(item) for item in result]

    def _fits(self, text: str) -> bool:
        tokens = self._model.tokenizer(text, truncation=False, verbose=False)
        return len(tokens["input_ids"]) <= self._max_length

    def _vector(self, vector) -> list[float]:
        if len(vector) != self.dimensions:
            raise ValueError("Embedding output does not match the model dimensions")
        return normalize_embedding(vector.tolist())
