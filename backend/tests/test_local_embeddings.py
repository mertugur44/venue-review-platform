import pytest

from app.rag.providers.embeddings.local import LocalModernBERTEmbeddingProvider


class LocalModelStub:
    device = "cpu"
    max_seq_length = 12
    prompts = {"query": "Query:{text}", "document": "{text}"}

    def __init__(self):
        self.calls = []

    def get_embedding_dimension(self):
        return 3

    def tokenizer(self, text, **kwargs):
        return {"input_ids": list(text)}

    def encode_query(self, texts, *, prompt, **kwargs):
        self.calls.append(("query", prompt, texts))
        return [self] * len(texts)

    def encode_document(self, texts, *, prompt, **kwargs):
        self.calls.append(("document", prompt, texts))
        return [self] * len(texts)

    def __len__(self):
        return 3

    def tolist(self):
        return [3, 4, 0]


def test_model_card_prompts_and_token_limits(monkeypatch):
    monkeypatch.delenv("RAG_EMBEDDING_QUERY_PROMPT", raising=False)
    monkeypatch.delenv("RAG_EMBEDDING_DOCUMENT_PROMPT", raising=False)
    model = LocalModelStub()
    provider = LocalModernBERTEmbeddingProvider(model, repo_id="test/model", revision="revision")
    assert provider.embed_query("sakin") == pytest.approx([0.6, 0.8, 0])
    assert provider.embed_documents(["Sessiz alan"])[0] == pytest.approx([0.6, 0.8, 0])
    assert model.calls == [("query", "Query:", ["sakin"]), ("document", "", ["Sessiz alan"])]
    with pytest.raises(ValueError, match="token limit"):
        provider.embed_query("sessiz yer")
    with pytest.raises(ValueError, match="token limit"):
        provider.embed_documents(["uzun bir yorum"])

    monkeypatch.setenv("RAG_EMBEDDING_DOCUMENT_PROMPT", "passage: ")
    configured = LocalModernBERTEmbeddingProvider(model, repo_id="test/model", revision="revision")
    assert configured.model_id != provider.model_id
    assert not configured.document_fits("Sessiz alan")
